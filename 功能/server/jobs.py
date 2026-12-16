"""Claim jobs once, resume remote polling, and install completed media atomically."""
import json
import logging
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import image_provider, video_provider
from .media import make_poster, probe


PROVIDERS = {'image': image_provider, 'video': video_provider}


class Worker:
    def __init__(self, store, providers=None, interval=2):
        self.store = store
        self.providers = PROVIDERS if providers is None else providers
        self.generated = store.root / '资产' / '工作台生成'
        self.generated.mkdir(parents=True, exist_ok=True)
        self.interval = interval
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name='manju-jobs', daemon=True)

    def start(self):
        self.store.recover_submissions()
        self.thread.start()

    def close(self):
        self.stopping.set()
        self.wake.set()
        self.thread.join()

    def _run(self):
        running = {}
        last_attempt = {}
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix='manju-upstream') as pool:
            while not self.stopping.is_set():
                for jid, future in list(running.items()):
                    if future.done():
                        del running[jid]
                        try:
                            future.result()
                        except Exception:
                            logging.exception('处理本地任务失败 %s', jid)
                try:
                    pending = self.store.pending()
                    pending.sort(key=lambda row: last_attempt.get(row['id'], 0))
                    for row in pending:
                        if len(running) >= 3:
                            break
                        if row['id'] not in running:
                            last_attempt[row['id']] = time.monotonic()
                            running[row['id']] = pool.submit(self.step, row)
                    last_attempt = {row['id']:last_attempt[row['id']] for row in pending if row['id'] in last_attempt}
                except Exception:
                    logging.exception('读取任务队列失败')
                self.wake.wait(self.interval)
                self.wake.clear()

    def step(self, row):
        jid = row['id']
        job = json.loads(row['spec'])
        provider = self.providers[job['kind']]
        if row['status'] == 'queued':
            if not self.store.transition(jid, 'queued', 'submitting'):
                return
            try:
                refs = [self.store.media_path(a) for a in job['refs']]
                remote = provider.submit(job, refs)
                if not isinstance(remote, str) or not remote:
                    raise RuntimeError('提交回执缺少任务编号，请核对上游记录')
            except Exception as exc:
                self.store.transition(jid, 'submitting', 'failed', error=str(exc)[:800])
                return
            self.store.transition(jid, 'submitting', 'running', remote=remote,
                                  video_parameters=job.get('videoParameters'))
            return
        final = self.generated / jid
        staging = self.generated / ('.' + jid + '.partial')
        try:
            if not final.exists():
                staging.mkdir(exist_ok=True)
                result = provider.poll(row['remote'], job, staging)
                if result is None:
                    return
                returned = Path(result['file'])
                if not returned.is_file() or returned.resolve().parent != staging.resolve():
                    raise RuntimeError('供应方没有返回有效的本地成片')
                is_image = job['kind'] == 'image'
                file = staging / ('image.png' if is_image else 'video.mp4')
                returned.replace(file)
                info = probe(file, job['kind'])
                if not is_image:
                    make_poster(file, staging / 'poster.jpg')
                meta = {**job, **{k:v for k,v in result.items() if k!='file'}, **info,
                        'remoteId':row['remote'], 'media':file.name}
                (staging / 'prompt.txt').write_text(job['prompt'], encoding='utf-8')
                (staging / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
                staging.replace(final)
            meta = json.loads((final / 'meta.json').read_text(encoding='utf-8'))
            poster = final / 'poster.jpg' if job['kind']=='video' else None
            self.store.finish(jid, final/meta['media'], poster, meta)
        except ConnectionError:
            # A known remote job can be safely polled again after transport errors.
            return
        except Exception as exc:
            self.store.transition(jid, 'running', 'failed', error=str(exc)[:800])
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
