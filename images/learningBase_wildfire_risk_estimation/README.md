# learningBase_wildfire_risk_estimation

Docker image based on `busybox`. It provides the training data at `/tmp/learningBase/train/` and the test data at `/tmp/learningBase/validation/`.

- **Owners:** Areeba Munir and Max Vogel
- **Course:** This image is created as part of the course `M. Grum: Advanced AI-based Application Systems` by the Junior Chair for Business Information Science, esp. AI-based Application Systems, at the University of Potsdam.
- **Data origin:** to be documented
- **License:** AGPL-3.0

## Build and test

The CSV files must be in `data/wildfire_risk_estimation/`. Run these commands in this folder (PowerShell):

```
$env:DOCKERHUB_USER = "<your Docker Hub name>"
docker volume create ai_system
docker compose build
docker compose up
docker compose push
```
