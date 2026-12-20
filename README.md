# Wildfire Risk Estimation

This project investigates whether an AI model can identify areas prone to forest fires using satellite data.
An artificial neural network (ANN) is trained on environmental data from the months before known fires and compared with an OLS regression model that solves the same task.

> **Status:** work in progress. Sections marked *planned* describe components that are not yet available.

## Ownership and course context

This repository is owned and maintained by:

- Areeba Munir
- Max Vogel

It was created as part of the course **M. Grum: Advanced AI-based Application Systems** by the Junior Chair for Business Information Science, esp. AI-based Application Systems, at the University of Potsdam.

It is a fork of [MarcusGrum/AI-CPS](https://github.com/MarcusGrum/AI-CPS), the platform for AI-based cyber-physical systems originally developed by Dr.-Ing. Marcus Grum. We reuse its repository structure and its concept of providing knowledge, activation, learning and code bases as Docker images.

## Approach

We study four European regions that were affected by forest fires in 2026:

| Region | Country |
|---|---|
| West of Madrid | Spain |
| West of Bordeaux | France |
| West of Athens | Greece |
| High Fens | Belgium |

For each region, we plan to use one day of data from each of the five months preceding the fire.

The data is arranged as NumPy arrays of the form `[layer, X, Y]`:

- **Layer 0** is the target and marks which pixels were affected by fire.
- **All other layers** are input variables.

Candidate input variables are vegetation index, soil moisture, drought indicators, elevation, land cover, temperature and precipitation.

## Data

*Planned.* The data will come from open European data sources. The exact sources and download steps will be documented here.

| File | Content |
|---|---|
| `joint_data_collection.csv` | Complete cleaned and normalized dataset |
| `training_data.csv` | 80 % of the joint dataset |
| `test_data.csv` | Remaining 20 % of the joint dataset |
| `activation_data.csv` | One entry of the test data, used to apply the models |

Raw satellite data is not stored in this repository because of its size.

## Repository structure

The top-level structure follows the original AI-CPS repository.

| Folder | Content |
|---|---|
| `code/dataPreparation/` | Cleaning and normalization of the data |
| `code/annModel/` | ANN scripts (*planned*) |
| `code/olsModel/` | OLS testing routine; model creation is *planned* |
| `code/evaluation/` | Comparison of ANN and OLS performance |
| `data/wildfire_risk_estimation/` | Prepared CSV files (*planned*) |
| `documentation/wildfire_risk_estimation/` | Performance results and plots (*planned*) |
| `images/*_wildfire_risk_estimation/` | Definitions of our Docker images |
| `scenarios/*_wildfire_risk_estimation/` | Docker Compose files for applying the models (*planned*) |

The remaining folders in `code/`, `images/` and `scenarios/` come from AI-CPS and serve as templates. Its example datasets and experiment results were removed and are available in the [original repository](https://github.com/MarcusGrum/AI-CPS).

## Docker images

The learning base and activation base are defined in `images/`, the other two are *planned*. All images will be published on Docker Hub, and the pull commands will be added here.

| Image | Content |
|---|---|
| `learningBase_wildfire_risk_estimation` | Training and test data |
| `activationBase_wildfire_risk_estimation` | Activation data |
| `knowledgeBase_wildfire_risk_estimation` | Trained ANN and OLS models |
| `codeBase_wildfire_risk_estimation` | Code for applying the models |

## Usage

*Planned.* All images exchange data through the external Docker volume `ai_system`, which is mounted at `/tmp`:

```
docker volume create ai_system
```

Instructions for applying the ANN and OLS models will follow with the Docker Compose files in `scenarios/`.

## License

This project is licensed under the [GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE), as is the original AI-CPS repository.
