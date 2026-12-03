"""Run in the isolated alignment environment too: python -m unittest discover
-s tests -p test_alignment_ctc.py. Uses synthetic samples, no model or cloud calls.
"""
import importlib.util
from types import SimpleNamespace
import unittest


@unittest.skipUnless(importlib.util.find_spec("torch"), "requires isolated alignment environment")
class ChunkedCTCTests(unittest.TestCase):
    def test_overlap_preserves_frame_order_and_audio_timebase(self):
        import torch
        from transformers import Wav2Vec2FeatureExtractor
        from app.alignment_worker import ChunkedCTC

        class FrameModel:
            config = SimpleNamespace(inputs_to_logits_ratio=320)

            def __init__(self):
                self.largest_input = 0

            def __call__(self, samples):
                self.largest_input = max(self.largest_input, samples.shape[1])
                frames = (samples.shape[1] - 400) // 320 + 1
                return SimpleNamespace(logits=samples[:, :frames*320:320, None])

        extractor = Wav2Vec2FeatureExtractor(sampling_rate=16000, do_normalize=False)
        for seconds in (3, 5):
            for length in (400, 15999, 80000, 80320, 160000, 320000, 320266):
                with self.subTest(seconds=seconds, length=length):
                    model = FrameModel()
                    waveform = torch.arange(length, dtype=torch.float32)[None, :] / 320
                    output = ChunkedCTC(model, extractor, seconds)(waveform).logits
                    expected_frames = (length-400)//320+1
                    torch.testing.assert_close(output.flatten(), torch.arange(expected_frames, dtype=torch.float32))
                    self.assertLessEqual(model.largest_input, seconds * 16000)


if __name__ == "__main__":
    unittest.main()
