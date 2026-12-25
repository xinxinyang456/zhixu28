"""Offline V3.4 Collector weights, using the shipped RapidOCR utilities.
No registry, network, model fallback or mutable global runtime overrides.
"""
from pathlib import Path
import threading
import numpy as np
import onnxruntime as ort
from rapidocr_onnxruntime import RapidOCR
from rapidocr_onnxruntime.ch_ppocr_v3_det.text_detect import TextDetector,DBPostProcess,create_operators
from rapidocr_onnxruntime.ch_ppocr_v3_rec.text_recognize import TextRecognizer,CTCLabelDecode
from rapidocr_onnxruntime.utils import LoadImage

class Model:
    def __init__(self,kind):
        p=Path(__file__).resolve().parent/'models'/('ch_PP-OCRv5_'+kind+'_mobile.onnx')
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=2
        opts.inter_op_num_threads=1
        opts.add_session_config_entry('session.intra_op.allow_spinning','0')
        self.session=ort.InferenceSession(str(p),sess_options=opts,providers=['CPUExecutionProvider'])
        self.name=self.session.get_inputs()[0].name
    def __call__(self,x):return self.session.run(None,{self.name:x})

class Detector(TextDetector):
    def __init__(self):
        self.preprocess_op=create_operators({
            'DetResizeForTest':dict(limit_side_len=1280,limit_type='max'),
            'NormalizeImage':dict(std=[.229,.224,.225],mean=[.485,.456,.406],scale='1./255.',order='hwc'),
            'ToCHWImage':None,'KeepKeys':{'keep_keys':['image','shape']}})
        self.postprocess_op=DBPostProcess(thresh=.3,box_thresh=.5,max_candidates=1000,
                                          unclip_ratio=1.55,use_dilation=True,score_mode='fast')
        self.infer=Model('det')

class Recognizer(TextRecognizer):
    def __init__(self):
        self.session=Model('rec')
        alphabet=self.session.session.get_modelmeta().custom_metadata_map['character'].splitlines()
        self.postprocess_op=CTCLabelDecode(alphabet)
        self.rec_batch_num=6
        self.rec_image_shape=[3,48,320]

class CollectorOCR(RapidOCR):
    def __init__(self):
        self.load_img=LoadImage()
        self.min_height=30
        self.width_height_ratio=8
        self.text_score=.5
        self.print_verbose=False
        self.use_angle_cls=False
        self.use_text_det=True
        self.text_detector=Detector()
        self.text_recognizer=Recognizer()
        self.lock=threading.RLock()

    def __call__(self,image,*,use_cls=False,use_det=True):
        with self.lock:
            if use_det:return super().__call__(image)
            h,w=image.shape[:2]
            lines,t=self.text_recognizer([image])
            return [([[0,0],[w,0],[w,h],[0,h]],text,score) for text,score in lines if score>=.5],t
