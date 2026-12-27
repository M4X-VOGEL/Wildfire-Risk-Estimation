import os

import ee
import json
import rasterio
import requests
import numpy as np

from typing import Any

def init_earth_engine():
    ee.Authenticate()
    ee.Initialize(project='wildfire-risk-estimation')


def download_individual_bands(identifier:str, bands: list, image: ee.Image, projection_info: Any, roi, output_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling for to large files and for bad requests

    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    for band in bands:
        url = image.getDownloadUrl({
            'bands': [band],
            'region': roi,
            'crs': projection_info['crs'],
            'crs_transform': projection_info['transform'],
            'format': 'GEO_TIFF'
        })

        response = requests.get(url)

        if response.status_code != 200:
            print(f'download failed for {band}!')
            print(response.text)
            response.raise_for_status()

        output_path = f'{output_folder}/{identifier}_{band}.tif'
        with open(output_path, 'wb') as file:
            file.write(response.content)
    return


def create_multiband_tiff(identifier: str, bands: list, input_folder: str, output_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling

    s2_band_names = {
        'B1': 'Aerosols',
        'B2': 'Blue',
        'B3': 'Green',
        'B4': 'Red',
        'B5': 'Red Edge 1',
        'B6': 'Red Edge 2',
        'B7': 'Red Edge 3',
        'B8': 'NIR',
        'B8A': 'Red Edge 4',
        'B9': 'Water Vapor',
        'B11': 'SWIR 1',
        'B12': 'SWIR 2',
    }

    input_files = [(f'{input_folder}/{identifier}_{band}.tif', s2_band_names[band]) for band in bands]

    output_path = f'{output_folder}/{identifier}_multiband.tif'

    if not os.path.exists(input_folder):
        os.makedirs(input_folder)
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    with rasterio.open(input_files[0][0]) as src0:
        profile = src0.profile.copy()

        profile.update(driver='GTiff', count=len(input_files))

        with rasterio.open(output_path, 'w', **profile) as dst:
            for i, (band_file, band_name) in enumerate(input_files, start=1):
                with rasterio.open(band_file) as src:
                    assert src.width == src0.width
                    assert src.height == src0.height
                    dst.write(src.read(1), i)
                dst.set_band_description(i, band_name)
    return


def extract_numpy_array(identifier: str, input_folder: str, output_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling

    input_path = f'{input_folder}/{identifier}_multiband.tif'
    output_path = f'{output_folder}/{identifier}_data_cube.npy'

    if not os.path.exists(input_folder):
        os.makedirs(input_folder)
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    with rasterio.open(input_path) as src:
        data = src.read()

    np.save(output_path, data)
    return data


def get_product_crs(image: ee.Image, band:str):
    # TODO: needs documentation

    return image.select(band).projection().getInfo()['crs']


def clip_image_bands(image: ee.Image, roi: ee.Geometry, bands: list):
    # TODO: needs documentation

    return image.select(bands).clip(roi)


def get_rescaled_projection_info(crs, scale):
    # TODO: needs documentation

    return ee.Projection(crs=crs).atScale(scale).getInfo()



def get_projected_roi(coords: list, crs, buffer=None):
    # TODO: needs documentation
    # TODO: variant for rectangles ?

    point_roi = (
        ee.Geometry.Point(coords, proj='EPSG:4326')
        .transform(proj=crs, maxError=1)
        .buffer(buffer)
        .bounds()
    )
    return point_roi


def read_params_from_file(file:str):
    # TODO: needs documentation
    with open(file, 'r') as f:
        params = json.load(f)

    return params


def main():
    # TODO: check if these paths still work later on
    single_band_dir = '../../data/wildfire_risk_estimation/raw//single_band_tif'
    multiband_dir = '../../data/wildfire_risk_estimation/raw/multiband_tif'
    numpy_dir = '../../data/wildfire_risk_estimation/raw/numpy'

    init_earth_engine()

    params = read_params_from_file('./regions_of_interest.json')

    for entry in params:
        identifier = entry['Name']
        product_id = entry['Sentinel 2 Product']
        bands = entry['Bands']
        poi = entry['POI']
        poi_buffer = entry['POI Buffer']
        scale = entry['Scale']

        collection = (
            ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
            .filter(ee.Filter.eq(name='PRODUCT_ID', value=product_id))
        )

        image = collection.first()

        crs = get_product_crs(image=image, band=bands[0])

        roi = get_projected_roi(coords=poi, crs=crs, buffer=poi_buffer)

        clipped_image = clip_image_bands(image=image, roi=roi, bands=bands)

        projection_info = get_rescaled_projection_info(crs=crs, scale=scale)

        download_individual_bands(
            identifier=identifier,
            bands=bands,
            image=clipped_image,
            projection_info=projection_info,
            roi=roi,
            output_folder=single_band_dir
        )

        create_multiband_tiff(identifier=identifier, bands=bands, input_folder=single_band_dir, output_folder=multiband_dir)

        extract_numpy_array(identifier=identifier, input_folder=multiband_dir, output_folder=numpy_dir)
    return

if __name__ == '__main__':
    main()
