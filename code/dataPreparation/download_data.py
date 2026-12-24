import json
import ee
import pandas as pd
import rasterio
import requests
import numpy as np
# deprecated
import io
import math

def init_earth_engine():
    ee.Authenticate()
    ee.Initialize(project='wildfire-risk-estimation')


def download_individual_bands(identifier, bands, dataset, projection_info, roi, output_folder):
    # TODO: needs documentation
    # TODO: needs error handling for to large files and for bad requests

    for band in bands:
        url = dataset.getDownloadUrl({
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


def create_multiband_tiff(identifier, bands, input_folder, output_folder):
    # TODO: needs documentation
    # TODO: needs error handling
    band_files = [f'{input_folder}/{identifier}_{band}.tif' for band in bands]

    output_path = f'{output_folder}/{identifier}_multiband.tif'

    with rasterio.open(band_files[0]) as src0:
        profile = src0.profile.copy()

        profile.update(driver='GTiff', count=len(band_files))

        with rasterio.open(output_path, 'w', **profile) as dst:
            for i, band_file in enumerate(band_files, start=1):
                with rasterio.open(band_file) as src:
                    assert src.width == src0.width
                    assert src.height == src0.height
                    dst.write(src.read(1), i)
    return


def extract_numpy_array(identifier, input_folder, output_folder):
    # TODO: needs documentation
    # TODO: needs error handling

    input_path = f'{input_folder}/{identifier}_multiband.tif'
    output_path = f'{output_folder}/{identifier}_data_cube.npy'

    with rasterio.open(input_path) as src:
        data = src.read()

    np.save(output_path, data)
    return data


def main():
    # TODO: these need to be read from file / as parameters
    band='B4'
    band_list = ['B2','B3','B4','B8','B11','B12']
    coords_crs = 'EPSG:4326'
    sent_crs = 'EPSG:32630'
    scale = 30
    roi = (
        ee.Geometry.Point(coords=[-4.51273, 40.38719], proj='EPSG:4326')
        .transform(proj=sent_crs, maxError=1)
        .buffer(30000)
        .bounds()
    )



    dataset = (
        ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
        .filter(ee.Filter.eq(
            'PRODUCT_ID',
            'S2A_MSIL2A_20260716T110651_N0512_R137_T30TUK_20260716T193709'
        ))
        .first()
    )

    # TODO: crs and scale needs to be read from file
    dataset = dataset.select(band_list).clip(roi)

    projection_info = ee.Projection(crs=sent_crs).atScale(scale).getInfo()

    download_individual_bands(
        identifier='Madrid',
        bands=band_list,
        dataset=dataset,
        projection_info=projection_info,
        roi=roi,
        output_folder='.'
    )

    create_multiband_tiff(identifier='Madrid', bands=band_list, input_folder='.', output_folder='.')

    extract_numpy_array(identifier='Madrid', input_folder='.', output_folder='.')
    return

if __name__ == '__main__':
    init_earth_engine()
    main()


