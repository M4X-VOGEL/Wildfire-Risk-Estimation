import os
import ee
import json
import httpx
import asyncio
import rasterio
import requests
import numpy as np
import pandas as pd
import geopandas as gpd

from shapely.geometry import Point
from rasterio.features import rasterize
from effis_client import fetch_perimeters, MODIS_LAYER, EFFIS_WFS_URL


#############
# Utilities #
#############

def init_earth_engine():
    # TODO: needs error handling
    # TODO: needs documentation
    ee.Authenticate()
    ee.Initialize(project='wildfire-risk-estimation')
    return


def read_params_from_file(file:str):
    # TODO: needs documentation
    # TODO: needs error handling
    with open(file, 'r') as f:
        params = json.load(f)

    return params


def get_previous_months(fire_date:str, months: int):
    # TODO: needs documentation
    # TODO: needs error handling
    fire_date = pd.to_datetime(fire_date)

    fire_month_start = fire_date - pd.offsets.DateOffset(days=fire_date.day-1)

    date_list = [[fire_month_start, fire_date]]

    for i in range(0,months-1):
        date_list.append([date_list[i][0] - pd.offsets.DateOffset(months=1), date_list[i][0]])

    date_list = [[date_list[i][0].isoformat(), date_list[i][1].isoformat()] for i in range(len(date_list))]

    return date_list[::-1]

##############
# Sentinel 2 #
##############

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


def get_sentinel_2_image(start_date:str, end_date:str, roi: ee.Geometry, max_cloud_percentage: int):
    # TODO: needs documentation
    # TODO: needs error handling
    collection = (
        ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
        .filterDate(start=start_date, end=end_date)
        .filterBounds(geometry=roi)
        .filter(ee.Filter.lt(name='CLOUDY_PIXEL_PERCENTAGE', value=max_cloud_percentage))
        .map(s2_cloud_mask_and_pixel_correction)
    )

    image = collection.median().clip(roi)

    return image


def get_sentinel_2_related_bands(roi: ee.Geometry, max_cloud_percentage: int, dates: list):
    # TODO: needs documentation
    # TODO: needs error handling
    sentinel_bands = get_sentinel_2_image(
        start_date=dates[-1][0],
        end_date=dates[-1][1],
        roi=roi,
        max_cloud_percentage=max_cloud_percentage
    )

    ndvi = sentinel_bands.normalizedDifference(['B8', 'B4']).rename('NDVI')
    ndwi = sentinel_bands.normalizedDifference(['B3', 'B8']).rename('NDWI')

    new_bands = ee.Image([ndvi, ndwi])
    image = sentinel_bands.addBands(srcImg=new_bands, overwrite=True)

    return image

#########
# EFFIS #
#########

async def download_burned_area_shapes(effis_folder: str, bbox: tuple, start_date: str, end_date: str):
    # TODO: needs documentation
    # TODO: needs error handling
    if not os.path.exists(effis_folder):
        os.makedirs(effis_folder)

    timeout = httpx.Timeout(
        timeout=120,
        connect=15,
    )

    async with httpx.AsyncClient(timeout=timeout) as client:
        burned_areas = await fetch_perimeters(
            client=client,
            bbox=bbox,
            start=pd.to_datetime(start_date).date(),
            end=pd.to_datetime(end_date).date(),
            url=EFFIS_WFS_URL,
            layer=MODIS_LAYER
        )
        gdf = gpd.GeoDataFrame.from_features(features=burned_areas.features, crs='EPSG:4326')
        gdf.to_file(filename=f'{effis_folder}/burned_areas.gpkg', driver='GPKG')
    return


def find_poi_burned_area_polygon(effis_folder: str, poi: Point):
    # TODO: needs documentation
    # TODO: needs error handling
    if not os.path.exists(effis_folder):
        raise ValueError('Effis folder does not exist!')

    gdf = gpd.read_file(f'{effis_folder}/burned_areas.gpkg')

    matches = gdf[gdf.geometry.contains(poi)]

    if matches.empty:
        raise ValueError('No burned area polygon at POI!')

    return matches.iloc[0]


def get_polygon_bbox(polygon: pd.Series):
    # TODO: needs documentation
    # TODO: needs error handling
    return polygon.geometry.bounds


def rasterize_burned_areas(identifier: str, polygon: pd.Series, single_band_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling
    if not os.path.exists(single_band_folder):
        raise ValueError('Single Band folder does not exist!')

    with rasterio.open(f'{single_band_folder}/{identifier}_B2.tif') as src:
        burned_area = rasterize(
            shapes=[(polygon.geometry,1)],
            out_shape=src.shape,
            transform=src.transform,
            fill=0,
            dtype='uint8'
        )

        profile = src.profile.copy()
        profile.update(
            count=1,
            dtype='uint8',
            nodata=None,
        )

        with rasterio.open(f'{single_band_folder}/{identifier}_BURNED.tif', 'w', **profile) as dst:
            dst.write(burned_area, 1)

    return


###################
# .TIF Management #
###################

def get_download_urls(identifier:str, bands: list, image: ee.Image, scale, roi, single_band_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling for to large files and for bad requests
    if not os.path.exists(single_band_folder):
        os.makedirs(single_band_folder)

    proj_info = image.select('B4').projection().atScale(meters=scale).getInfo()

    urls = [
        image.getDownloadUrl({
            'bands': [band],
            'region': roi,
            'crs': proj_info['crs'],
            'crs_transform': proj_info['transform'],
            'format': 'GEO_TIFF'
        })
        for band in bands
    ]

    ids = [f'{identifier}_{band}' for band in bands]
    latest_update = [pd.Timestamp.now().strftime('%Y-%m-%d %X')]*len(bands)

    if os.path.exists(f'{single_band_folder}/URL_List.csv'):
        existing_df = pd.read_csv(f'{single_band_folder}/URL_List.csv')
    else:
        existing_df = pd.DataFrame(columns=['identifier', 'LatestUpdate', 'URLs'])

    new_df = pd.DataFrame({'identifier': ids, 'LatestUpdate': latest_update, 'URLs': urls})

    df = pd.concat([existing_df, new_df], ignore_index=True)

    df['LatestUpdate'] = pd.to_datetime(df['LatestUpdate'])

    df = (
        df.sort_values(by=['LatestUpdate'])
        .drop_duplicates(subset=['identifier'], keep='last')
        .reset_index(drop=True)
    )

    df.to_csv(f'{single_band_folder}/URL_List.csv', index=False)
    return


def download_single_band_tif(single_band_folder: str):
    # TODO: needs documentation
    # TODO: needs Error handling
    if not os.path.exists(single_band_folder):
        raise ValueError('Single band folder does not exist!')
    if not os.path.exists(f'{single_band_folder}/URL_List.csv'):
        raise ValueError('URL_List.csv does not exist!')

    df = pd.read_csv(f'{single_band_folder}/URL_List.csv')

    for row in df.itertuples(index=False):

        response = requests.get(str(row.URLs))

        if response.status_code != 200:
            print(f'download failed for {row.identifier}!')
            print(response.text)
            response.raise_for_status()

        output_path = f'{single_band_folder}/{row.identifier}.tif'

        with open(output_path, 'wb') as file:
            file.write(response.content)
    return


def create_multiband_tiff(identifier: str, bands: list, single_band_folder: str, multiband_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling
    sentinel_2_translator = {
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

    band_names = [sentinel_2_translator[name] if name in sentinel_2_translator else name for name in bands]

    input_files = [(f'{single_band_folder}/{identifier}_{bands[i]}.tif', band_names[i]) for i in range(len(bands))]
    output_path = f'{multiband_folder}/{identifier}_multiband.tif'

    if not os.path.exists(single_band_folder):
        raise ValueError('Single Band folder does not exist!')
    if not os.path.exists(multiband_folder):
        os.makedirs(multiband_folder)

    with rasterio.open(input_files[1][0]) as src0:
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


def extract_numpy_array(identifier: str, multiband_folder: str, numpy_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling

    input_path = f'{multiband_folder}/{identifier}_multiband.tif'
    output_path = f'{numpy_folder}/{identifier}_data_cube.npy'

    if not os.path.exists(multiband_folder):
        raise ValueError('Multiband folder does not exist!')
    if not os.path.exists(numpy_folder):
        os.makedirs(numpy_folder)

    with rasterio.open(input_path) as src:
        data = src.read()

    np.save(output_path, data)

    return data

########
# Main #
########

def main():

    ##### DATA LOCATIONS #####

    # TODO: check if these paths still work later on
    regions_of_interest_file = './regions_of_interest.json'
    single_band_dir = '../../data/wildfire_risk_estimation/raw//single_band_tif'
    multiband_dir = '../../data/wildfire_risk_estimation/raw/multiband_tif'
    numpy_dir = '../../data/wildfire_risk_estimation/raw/numpy'
    effis_dir = '../../data/wildfire_risk_estimation/effis'

    ##### EFFIS SETUP #####

    effis_bbox = (-10, 35, 30, 60)  # West, South, East, North
    effs_date_range = ("2026-01-01", "2026-12-31")  # Start, End

    if not os.path.exists(f'{effis_dir}/burned_areas.gpkg'):
        asyncio.run(
            download_burned_area_shapes(
                effis_folder=effis_dir,
                bbox=effis_bbox,
                start_date=effs_date_range[0],
                end_date=effs_date_range[1],
            )
        )

    ##### GOOGLE EARTH ENGINE STUFF

    init_earth_engine()

    regions = read_params_from_file(regions_of_interest_file)

    region = regions[0]

    identifier = region['NAME']
    poi = Point(region['LONGITUDE'], region['LATITUDE'])
    scale = region['SCALE']

    bands = ['B2', 'B3', 'B4']
    # bands = ['B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B8A', 'B9', 'B11', 'B12', 'NDVI', 'NDWI']
    max_cloud_percentage = 20

    poi_polygon = find_poi_burned_area_polygon(
        effis_folder=effis_dir,
        poi=poi,
    )

    fire_date = poi_polygon['FIREDATE']

    roi = ee.Geometry.Rectangle(
        coords=get_polygon_bbox(poi_polygon)
    )

    dates = get_previous_months(
        fire_date=fire_date,
        months=5
    )

    image = get_sentinel_2_related_bands(
        roi=roi,
        max_cloud_percentage=max_cloud_percentage,
        dates=dates # TODO: this currently uses only the final month
    )

    get_download_urls(
        identifier=identifier,
        bands=bands,
        image=image,
        scale=scale,
        roi=roi,
        single_band_folder=single_band_dir
    )

    download_single_band_tif(
        single_band_folder=single_band_dir
    )

    rasterize_burned_areas(
        identifier=identifier,
        polygon=poi_polygon,
        single_band_folder=single_band_dir,
    )

    bands.insert(0,'BURNED')

    create_multiband_tiff(
        identifier=identifier,
        bands=bands,
        single_band_folder=single_band_dir,
        multiband_folder=multiband_dir
    )

    extract_numpy_array(
        identifier=identifier,
        multiband_folder=multiband_dir,
        numpy_folder=numpy_dir
    )

    return



if __name__ == '__main__':
    main()
