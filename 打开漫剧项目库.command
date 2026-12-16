#!/bin/zsh
set -eu
studio_dir=${0:A:h}
address=http://127.0.0.1:8791
ready() { curl --noproxy '*' -fsS --max-time 2 "$address/api/projects" -o /dev/null 2>/dev/null; }
if ! ready; then
  mkdir -p "$studio_dir/功能/data"
  nohup /opt/homebrew/bin/python3 -B "$studio_dir/功能/start.py" --workspace "$studio_dir" --port 8791 </dev/null >>"$studio_dir/功能/data/service.log" 2>&1 &
  for attempt in {1..40}; do
    if ready; then break; fi
    sleep 0.25
  done
fi
if ! ready; then
  echo '项目库未能启动，请查看 功能/data/service.log。'
  exit 1
fi
open "$address/#projects"
