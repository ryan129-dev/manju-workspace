"""Read-only storyboard projection with support for earlier project records."""

from .store import numeric


def _linked_assets(graph, source, target, kind):
    """Asset references connected to the shot by a specific kind of edge."""
    linked_nodes = set()
    for edge in graph.get('edges', []):
        if source is None and edge.get('to') == target:
            linked_nodes.add(edge.get('from'))
        elif target is None and edge.get('from') == source:
            linked_nodes.add(edge.get('to'))
    return {node['id']: node['ref'] for node in graph.get('nodes', [])
            if node.get('id') in linked_nodes and node.get('kind') == kind and node.get('ref')}


def _only_reference(refs):
    unique = set(refs)
    return next(iter(unique)) if len(unique) == 1 else None


def _legacy_duration(value):
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return 0
    return value if numeric(value) and value > 0 else 0


def _frame_id(shot, graph, image_urls):
    if 'frameAssetId' in shot:
        return shot['frameAssetId']
    outputs = _linked_assets(graph, 'shot', None, 'image')
    selected = outputs.get(graph.get('videoFrameNodeId'))
    if selected is not None:
        return selected
    if shot.get('image'):
        return _only_reference(image_urls.get(shot['image'], ()))
    return _only_reference(outputs.values())


def _scene(shot, graph, saved_scenes, assets, catalog):
    if 'sceneId' in shot:
        scene = saved_scenes.get(shot['sceneId'])
        if scene is None:
            return None
        return {'id': scene['id'], 'title': scene['title'],
                'reference': catalog.get(scene.get('referenceAssetId')),
                'fourGrid': scene.get('fourGrid') is True}

    inputs = _linked_assets(graph, None, 'shot', 'asset')
    aid = _only_reference(ref for ref in inputs.values() if assets.get(ref, {}).get('type') == '场景')
    if aid is None:
        return None
    asset = assets[aid]
    title = asset['title']
    four_grid = ('四宫格' in asset.get('tags', ()) or title.endswith('场景四宫格'))
    return {'id': aid, 'title': title, 'reference': catalog.get(aid), 'fourGrid': four_grid}


def storyboard_shots(state, images):
    """Only expose playable image references from this project's media catalog."""
    catalog = {image['id']: image for image in images}
    assets = {asset['id']: asset for asset in state['assets']}
    saved_scenes = {scene['id']: scene for scene in state.get('storyboardScenes', [])}
    graphs = {graph.get('shotId', shot['id']): graph
              for shot, graph in zip(state['shots'], state.get('graphs', []))}
    image_urls = {}
    for aid in catalog.keys() & assets.keys():
        for field in ('url', 'image'):
            url = assets[aid].get(field)
            if url:
                image_urls.setdefault(url, set()).add(aid)

    shots = []
    start = 0
    for shot in state['shots']:
        graph = graphs.get(shot['id'], {})
        duration = _legacy_duration(shot.get('duration'))
        end = round(start + duration, 6)
        preview = {key: shot.get(key, '') for key in ('id', 'title', 'duration', 'camera', 'desc')}
        if duration:
            preview['duration'] = duration
        preview.update((key, shot[key]) for key in ('action', 'effects', 'dialogue', 'sound') if key in shot)
        preview.update(start=start, end=end, frame=catalog.get(_frame_id(shot, graph, image_urls)),
                       scene=_scene(shot, graph, saved_scenes, assets, catalog))
        shots.append(preview)
        start = end
    return shots
