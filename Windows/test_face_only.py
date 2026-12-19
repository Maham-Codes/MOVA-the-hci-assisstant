import traceback
from mova.detectors import FaceDetector

try:
    print("1. Creating FaceDetector...", flush=True)
    face = FaceDetector()
    print("2. FaceDetector created.", flush=True)

    face.close()
    print("3. FaceDetector closed.", flush=True)

except BaseException:
    traceback.print_exc()
