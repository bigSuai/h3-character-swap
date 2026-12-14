"""Reference identity/order and geometry guards, independent of GPU execution."""
import copy
import unittest
from h3_reference_graph import build_reference_graph
from h3_api_graph import validate_graph

def fixture():
    return dict(name='check', generation=dict(width=1280,height=736,frames=124,seed=7,output_width=1280,output_height=720),
        images=[dict(file='identity.png',role='identity')],
        videos=[dict(file='motion.mp4',role='motion',use_audio=True)],
        audios=[dict(file='voice.wav',role='voice')],
        prompt='subject_definitions: <Picture 1> <Video 1> <Audio 1> <Audio 2>\nsummary:\nretention_analysis:\ndetailed_description:\noverall_soundscape:\nnon_diegetic_music:')

class ReferenceGraphTests(unittest.TestCase):
    def test_actual_video_sound_precedes_standalone_voice(self):
        graph, bindings = build_reference_graph(fixture())
        tags={b['tag']:b for b in bindings}
        self.assertEqual(tags['<Audio 1>']['kind'],'paired_audio')
        self.assertEqual(tags['<Audio 2>']['file'],'voice.wav')
        self.assertEqual(graph['104']['inputs']['ref_audios.ref_audio_0'],['301',0])
        self.assertEqual(graph['50']['inputs']['y'],8)
    def test_unwired_prompt_reference_is_rejected(self):
        config=fixture(); config['prompt']+=' <Picture 2>'
        with self.assertRaises(ValueError): build_reference_graph(config)
    def test_reference_path_escape_is_rejected(self):
        config=fixture(); config['images'][0]['file']='../other-user.png'
        with self.assertRaises(ValueError): build_reference_graph(config)
    def test_output_upscale_is_rejected(self):
        config=fixture(); config['generation']['output_width']=1920
        with self.assertRaises(ValueError): build_reference_graph(config)
    def test_model_file_count_limit_is_enforced(self):
        config=fixture(); config['images']*=10
        with self.assertRaises(ValueError): build_reference_graph(config)
    def test_frontend_canvas_only_video_preview_is_not_an_input(self):
        schema={'LoadVideo':{'input':{'required':{'file':['COMBO',{'options':['motion.mp4']}]}},'output':['VIDEO']}}
        graph={'1':{'class_type':'LoadVideo','inputs':{'file':'motion.mp4','video-preview':''}}}
        validate_graph(graph,schema)
        graph['1']['inputs']['wrong_file_override']='other.mp4'
        with self.assertRaises(ValueError): validate_graph(graph,schema)

if __name__=='__main__': unittest.main()
