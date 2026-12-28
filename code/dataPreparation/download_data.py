import os
import ee
import json
import rasterio
import requests
import numpy as np
import pandas as pd


def init_earth_engine():
    ee.Authenticate()
    ee.Initialize(project='wildfire-risk-estimation')


def read_params_from_file(file:str):
    # TODO: needs documentation
    with open(file, 'r') as f:
        params = json.load(f)

    return params


def get_previous_5_months(fire_date:str):
    fire_date = pd.to_datetime(fire_date)

    fire_month_start = fire_date - pd.offsets.DateOffset(days=fire_date.day-1)

    date_list = [[fire_month_start, fire_date]]

    for i in range(0,4):
        date_list.append([date_list[i][0] - pd.offsets.DateOffset(months=1), date_list[i][0]])

    date_list = [[date_list[i][0].isoformat(), date_list[i][1].isoformat()] for i in range(len(date_list))]

    return date_list[::-1]


def s2_cloud_mask_and_pixel_correction(image: ee.Image):
    # TODO: needs documentation, see GEE Sentinel 2 Product description.

    cloud_info = image.select('QA60')

    cloud_bit_mask = 1 << 10
    cirrus_bit_mask = 1 << 11

    mask = (
        cloud_info.bitwiseAnd(cloud_bit_mask)
        .eq(0)
        .And(cloud_info.bitwiseAnd(cirrus_bit_mask).eq(0))
    )

    return image.updateMask(mask).divide(10000)


def get_sentinel_2_image_and_projection(start_date:str, end_date:str, poi: ee.Geometry, max_cloud_percentage: int):
    collection = (
        ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
        .filterDate(start=start_date, end=end_date)
        .filterBounds(geometry=poi)
        .filter(ee.Filter.lt(name='CLOUDY_PIXEL_PERCENTAGE', value=max_cloud_percentage))
        .map(s2_cloud_mask_and_pixel_correction)
    )

    projection = collection.first().select('B4').projection()

    image = collection.median().clip(poi)

    return image, projection


def download_individual_bands(
        identifier:str,
        bands: list,
        image: ee.Image,
        projection,
        scale,
        roi,
        output_folder: str,
):
    # TODO: needs documentation
    # TODO: needs error handling for to large files and for bad requests

    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    proj_info = projection.atScale(meters=scale).getInfo()

    for band in bands:
        url = image.getDownloadUrl({
            'bands': [band],
            'region': roi,
            'crs': proj_info['crs'],
            'crs_transform': proj_info['transform'],
            'format': 'GEO_TIFF'
        })

        #TODO: Split url genenration and actual download for failsave incase a download goes bad the urls still exists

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
    # TODO: band names need rework once more extra layers are done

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
        'NDVI': 'NDVI'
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


def main():
    # TODO: check if these paths still work later on
    single_band_dir = '../../data/wildfire_risk_estimation/raw//single_band_tif'
    multiband_dir = '../../data/wildfire_risk_estimation/raw/multiband_tif'
    numpy_dir = '../../data/wildfire_risk_estimation/raw/numpy'

    params = read_params_from_file('./regions_of_interest.json')

    init_earth_engine()

    entry = params[0]

    identifier = entry['Name']
    dates = get_previous_5_months(entry['Fire Date'])
    poi = ee.Geometry.Point(entry['POI']).buffer(entry['POI Buffer']).bounds()
    scale = entry['Scale']

    # bands = ['NDVI']
    # bands = ['B2', 'B3', 'B4']
    # bands = ['B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B8A', 'B9', 'B11', 'B12', 'NDVI']
    bands = ['B4', 'B8', 'NDVI']
    max_cloud_percentage = 20

    sentinel_bands, sentinel_projection = get_sentinel_2_image_and_projection(
        start_date=dates[-1][0],
        end_date=dates[-1][1],
        poi=poi,
        max_cloud_percentage=max_cloud_percentage
    )

    ndvi = sentinel_bands.normalizedDifference(['B8','B4']).rename('NDVI')
    image = sentinel_bands.addBands(ndvi)

    download_individual_bands(
        identifier=identifier,
        bands=bands,
        image=image,
        projection=sentinel_projection,
        scale=scale,
        roi=poi,
        output_folder=single_band_dir
    )

    create_multiband_tiff(identifier=identifier, bands=bands, input_folder=single_band_dir, output_folder=multiband_dir)

    extract_numpy_array(identifier=identifier, input_folder=multiband_dir, output_folder=numpy_dir)

    return



if __name__ == '__main__':
    main()
