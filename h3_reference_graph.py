"""Native H3 Ref2VA graph with explicit, checked image/video/voice bindings."""
from pathlib import PurePosixPath
import re
from h3_api_graph import align_frames, validate_graph

MODEL = 'minimax_h3_ref2va_pruned_int8_convrot.safetensors'
MODEL_SHA = '9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779'
MODEL_SIZE = 20970379616

def input_name(value):
    if not isinstance(value, str) or not value or '\\' in value:
        raise ValueError('Input names must be nonempty relative POSIX paths')
    p = PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or ':' in value:
        raise ValueError('Input path escapes the H3 input directory')
    return str(p)

def build_reference_graph(config):
    name = config['name']
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', name):
        raise ValueError('Invalid job name')
    images, videos, audios = (config.get(k, []) for k in ('images', 'videos', 'audios'))
    if len(images) > 9 or len(videos) > 3 or len(audios) > 3:
        raise ValueError('Reference type count exceeds H3 limits')
    if not images and not videos:
        raise ValueError('Reference generation needs an image or video')
    if len(images) + len(videos) + len(audios) > 12:
        raise ValueError('More than twelve source files')
    settings = config['generation']
    width, height = settings['width'], settings['height']
    if any(type(v) is not int or v < 32 or v % 32 for v in (width, height)):
        raise ValueError('Canvas sides must be positive multiples of 32')
    if width * height > 768 * 1344:
        raise ValueError('Canvas exceeds the released base-model pixel budget')
    frames = align_frames(settings['frames'])
    steps = settings.get('steps', 20)
    seed = settings['seed']
    if type(steps) is not int or not 1 <= steps <= 100:
        raise ValueError('Invalid step count')
    if type(seed) is not int or not 0 <= seed < 2 ** 64:
        raise ValueError('Invalid seed')
    crop_width, crop_height = settings.get('output_width', width), settings.get('output_height', height)
    if any(type(v) is not int or v < 2 or v % 2 for v in (crop_width, crop_height)):
        raise ValueError('Output crop must have positive even dimensions')
    if crop_width > width or crop_height > height:
        raise ValueError('Output must be a crop, never an upscale')
    prompt = config['prompt']
    for field in ('subject_definitions:', 'summary:', 'retention_analysis:', 'detailed_description:', 'overall_soundscape:', 'non_diegetic_music:'):
        if field not in prompt:
            raise ValueError('Missing official R2V prompt section: ' + field)

    def n(kind, **inputs):
        return {'class_type': kind, 'inputs': inputs}

    graph = {
        '11': n('VAELoader', vae_name='minimax_h3_video_vae_fp16.safetensors'),
        '24': n('VAELoader', vae_name='minimax_h3_audio_vae_fp32.safetensors'),
        '13': n('CLIPLoaderGGUF', clip_name='qwen3vl-32B-MiniMax-H3-Q4_K_M.gguf', type='minimax'),
        '140': n('UNETLoader', unet_name=MODEL, weight_dtype='default'),
        '104': n('MiniMaxH3ReferenceToVideo', clip=['13', 0], vae=['11', 0], audio_vae=['24', 0],
                 prompt=prompt, width=width, height=height, length=frames,
                 ref_image_size=settings.get('ref_image_size', 'match')),
        '15': n('RandomNoise', noise_seed=seed),
        '16': n('BasicGuider', model=['140', 0], conditioning=['104', 0]),
        '17': n('KSamplerSelect', sampler_name=settings.get('sampler', 'res_multistep')),
        '9': n('BasicScheduler', model=['140', 0], scheduler=settings.get('scheduler', 'beta'), steps=steps, denoise=1.0),
        '14': n('SamplerCustomAdvanced', noise=['15', 0], guider=['16', 0], sampler=['17', 0], sigmas=['9', 0], latent_image=['104', 1]),
        '10': n('VAEDecode', samples=['14', 0], vae=['11', 0]),
        '23': n('VAEDecodeAudio', samples=['14', 0], vae=['24', 0]),
        '50': n('ImageCrop', image=['10', 0], width=crop_width, height=crop_height,
                x=(width-crop_width)//2, y=(height-crop_height)//2),
        '91': n('CreateVideo', images=['50', 0], audio=['23', 0], fps=24.0, bit_depth=8),
        '92': n('SaveVideo', video=['91', 0], filename_prefix='h3_swap/'+name,
                **{'format':'auto', 'format.codec':'auto'}),
    }
    bindings = []
    condition = graph['104']['inputs']
    audio_number = 0
    for index, item in enumerate(images):
        node_id = str(201 + index)
        graph[node_id] = n('LoadImage', image=input_name(item['file']))
        condition[f'ref_images.ref_image_{index}'] = [node_id, 0]
        bindings.append(dict(tag=f'<Picture {index+1}>', kind='image', node_id=node_id, **item))
    for index, item in enumerate(videos):
        node_id, components = str(401+index), str(451+index)
        graph[node_id] = n('LoadVideo', file=input_name(item['file']))
        graph[components] = n('GetVideoComponents', video=[node_id, 0])
        condition[f'ref_videos.ref_video_{index}'] = [components, 0]
        bindings.append(dict(tag=f'<Video {index+1}>', kind='video', node_id=node_id, **item))
        if item.get('use_audio', False):
            audio_number += 1
            condition[f'ref_video_audios.ref_video_audio_{index}'] = [components, 1]
            bindings.append(dict(tag=f'<Audio {audio_number}>', kind='paired_audio', node_id=components, **item))
    for index, item in enumerate(audios):
        audio_number += 1
        node_id = str(301+index)
        graph[node_id] = n('LoadAudio', audio=input_name(item['file']))
        condition[f'ref_audios.ref_audio_{index}'] = [node_id, 0]
        bindings.append(dict(tag=f'<Audio {audio_number}>', kind='audio', node_id=node_id, **item))
    expected = {item['tag'] for item in bindings}
    actual = set(re.findall(r'<(?:Picture|Video|Audio)\s+\d+>', prompt))
    if expected != actual:
        raise ValueError(f'Reference tags and actual bindings differ: expected={sorted(expected)}, actual={sorted(actual)}')
    for node_id, node in graph.items():
        node['_meta'] = {'title': node['class_type']}
    graph['104']['_meta']['title'] = '01 · 全能参考提示词 / 尺寸 / 时长'
    graph['92']['_meta']['title'] = '04 · 720p 有声视频输出'
    for binding in bindings:
        graph[binding['node_id']]['_meta']['title'] = binding['tag'] + ' · ' + binding['role']
    return graph, bindings
