# Models

- `yunet.onnx`: YuNet face detector (face_detection_yunet_2023mar) from https://github.com/opencv/opencv_zoo, MIT licence.
- `selfie_segmenter.tflite`: MediaPipe Selfie Segmenter from https://ai.google.dev/edge/mediapipe/solutions/vision/image_segmenter, Apache License 2.0.

## Fonts (assets/fonts)

All bundled fonts are under the SIL Open Font License 1.1 (license texts next to the files):
Montserrat, Inter (incl. the generated "Inter Black" weight-900 instance), Anton, Archivo Black,
Playfair Display, Permanent Marker (Apache 2.0, see LICENSE-PermanentMarker.txt), Space Mono,
Instrument Serif, Noto Sans Telugu (Regular, Bold, and Black renamed "Noto Sans Telugu Black"),
JetBrains Mono (Regular, Bold).

## Video effects (app/fx)

`app/fx/engine.py` is the effects engine from claude-video-effects by Vibha Ramprakash (MIT licence, `app/fx/LICENSE`),
with small changes (font/model paths, a callable `run()`, a 60 fps option, a guard for single labels). Its fonts in
`app/fx/fonts` keep their own licences (OFL / Apache 2.0 texts in that folder).
