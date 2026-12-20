# syntax=docker/dockerfile:1
FROM busybox
COPY README.md /learningBase/Readme.md
COPY --from=data training_data.csv /learningBase/train/training_data.csv
COPY --from=data test_data.csv /learningBase/validation/test_data.csv
