import os
import ee
import glob
import httpx
import asyncio
import rasterio
import requests
import numpy as np
import pandas as pd
import geopandas as gpd

from rasterio.io import MemoryFile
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


def get_region_info_from_file(file:str):
    # TODO: needs documentation
    # TODO: needs error handling
    df = pd.read_json(file)

    gdf = gpd.GeoDataFrame(
        df[['name', 'scale']],
        geometry=gpd.points_from_xy(df.longitude, df.latitude),
        crs='EPSG:4326'
    ).rename_geometry('poi')

    return gdf


def get_monthly_intervals(regions:gpd.GeoDataFrame, months: int):
    # TODO: needs documentation
    # TODO: needs error handling
    fire_dates = regions.fire_date

    monthly_list = []

    for fire_date in fire_dates:
        fire_date = fire_date.replace(hour=0, minute=0, second=0, microsecond=0)

        fire_month_start = fire_date - pd.offsets.DateOffset(days=fire_date.day-1)

        date_list = [[fire_month_start, fire_date]]

        for i in range(0,months-1):
            date_list.append([date_list[i][0] - pd.offsets.DateOffset(months=1), date_list[i][0]])

        date_list = [[date_list[i][0].isoformat(), date_list[i][1].isoformat()] for i in range(len(date_list))]

        monthly_list.append(date_list[::-1])

    regions['monthly_intervals'] = monthly_list
    return


def translate_band_name(name:str):
    # TODO: needs documentation
    # TODO: needs error handling
    sen2_dict = {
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
    band, *suffix = name.split('_')
    translated = sen2_dict.get(band,band)

    if suffix:
        translated = translated + '_' + '_'.join(suffix)

    return translated

##############################
# Single Band Image Creation #
##############################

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


def get_sentinel_2_bands(start_date:str, end_date:str, roi: ee.Geometry, max_cloud_percentage: int):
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


def get_elevation_bands(do_elevation: bool, do_slope: bool, do_aspect: bool):
    # TODO: needs documentation
    # TODO: needs error handling
    elevation = ee.Image('USGS/SRTMGL1_003').select('elevation')

    bands = []
    names = []

    if do_elevation:
        bands.append(elevation.rename('ELEVATION'))
        names.append('ELEVATION')

    if do_slope:
        slope = ee.Terrain.slope(elevation)
        bands.append(slope.rename('SLOPE'))
        names.append('SLOPE')

    if do_aspect:
        aspect = ee.Terrain.aspect(elevation)
        bands.append(aspect.rename('ASPECT'))
        names.append('ASPECT')

    return bands, names


def get_land_cover_bands(roi: ee.Geometry, fire_date: pd.Timestamp):
    # TODO: needs documentation
    # TODO: needs error handling
    fire_date= fire_date.replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = fire_date - pd.Timedelta(days=30)
    end_date = fire_date.isoformat()
    start_date = start_date.isoformat()

    probability_bands = [
        'water',
        'trees',
        'grass',
        'flooded_vegetation',
        'crops',
        'shrub_and_scrub',
        'built',
        'bare',
        'snow_and_ice',
    ]

    # This uses only the label band containing the most probable LC class
    # to get the probability bands select probability_bands and rename all bands accordingly
    image = (
        ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1')
        .filterDate(start=start_date, end=end_date)
        .filterBounds(geometry=roi)
        .sort(prop='system:time_start', ascending=False)
        .first()
        .select('label')
        .clip(roi)
    )

    new_names = ['LAND_COVER']

    return image.rename(new_names), new_names


###############################
# Multiband Image Composition #
###############################

def create_multiband_images(regions: gpd.GeoDataFrame):
    # TODO: needs documentation
    # TODO: needs error handling
    max_cloud_percentage = 20

    sen2_bands = ['B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B8A', 'B9', 'B11', 'B12']

    image_list = []

    for region in regions.itertuples():
        # check which bands to create
        do_sen2 = True if set(sen2_bands) & set(region.bands) else False
        do_ndvi = 'NDVI' in region.bands
        do_ndwi = 'NDWI' in region.bands
        do_elevation = 'ELEVATION' in region.bands
        do_slope = 'SLOPE' in region.bands
        do_aspect = 'ASPECT' in region.bands
        do_land_cover = 'LAND_COVER' in region.bands

        band_list = []
        new_band_names = []

        sen2_dependent = [do_ndvi, do_ndwi]

        ### put all monthly images in the inner loop ###
        for start, end in region.monthly_intervals:
            year_month = start[:7].replace('-','_')

            if do_sen2 or any(sen2_dependent):
                sen2 = get_sentinel_2_bands(
                    start_date=start, end_date=end,
                    roi=region.roi, max_cloud_percentage=max_cloud_percentage
                )

                ### put all sentinel 2 dependent bands here ###

                if do_ndvi:
                    ndvi = sen2.normalizedDifference(['B8', 'B4']).rename('NDVI')
                    ndvi, names = rename_monthly_bands(bands=['NDVI'], image=ndvi, year_month=year_month)
                    band_list.append(ndvi)
                    new_band_names.extend(names)

                if do_ndwi:
                    ndwi = sen2.normalizedDifference(['B3', 'B8']).rename('NDWI')
                    ndwi, names = rename_monthly_bands(bands=['NDWI'], image=ndwi, year_month=year_month)
                    band_list.append(ndwi)
                    new_band_names.extend(names)

                ### end of sentinel 2 dependency ###

                if do_sen2:
                    requested_bands = [band for band in sen2_bands if band in region.bands]
                    sen2, names = rename_monthly_bands(bands=requested_bands, image=sen2, year_month=year_month)
                    band_list.append(sen2)
                    new_band_names.extend(names)

        ### end of monthly images ###

        ### put all one time images after this point ###

        elevation_bands, names = get_elevation_bands(do_elevation=do_elevation, do_slope=do_slope, do_aspect=do_aspect)
        band_list.extend(elevation_bands)
        new_band_names.extend(names)

        if do_land_cover:
            # if using all 9 probability bands instead of label change to band_list.extend()
            land_cover, names = get_land_cover_bands(roi=region.roi, fire_date=region.fire_date)
            band_list.append(land_cover)
            new_band_names.extend(names)

        ### End of one time images ###

        regions.at[region.Index, 'bands'] = new_band_names

        # combine all images into one multiband image
        new_bands = ee.Image.cat(band_list)
        image_list.append(new_bands)
    regions['image'] = image_list
    return


def rename_monthly_bands(bands: list, image: ee.Image, year_month: str):
    # TODO: needs documentation
    # TODO: needs error handling

    band_map = {
        band: f'{band}_{year_month}'
        for band in bands
    }

    image = image.select(
        selectors=list(band_map.keys()),
        names=list(band_map.values()),
    )

    return image, list(band_map.values())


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


def get_poi_polygon_info(effis_folder: str, regions: gpd.GeoDataFrame):
    # TODO: needs documentation
    # TODO: needs error handling
    if not os.path.exists(effis_folder):
        raise ValueError('Effis folder does not exist!')

    burned_areas = gpd.read_file(f'{effis_folder}/burned_areas.gpkg')

    burned_areas = burned_areas[
        ['FIREDATE', 'geometry']
    ].rename(columns={'FIREDATE': 'fire_date'}).to_crs(regions.crs)

    matches = gpd.sjoin(
        regions[['poi']],
        burned_areas,
        how='left',
        predicate='within'
    )

    counts = matches.groupby(level=0)['index_right'].count()
    missing = counts[counts == 0].index.tolist()

    if missing:
        areas = regions.loc[missing, 'name'].tolist()
        raise ValueError(f'No burned area polygon at POIs {areas}!')

    first_matches = matches[~matches.index.duplicated(keep='first')]

    regions['fire_date'] = pd.to_datetime(first_matches['fire_date'])
    regions['polygon'] = gpd.GeoSeries(
        [
            burned_areas.geometry.iloc[int(idx)]
            for idx in first_matches['index_right']
        ],
        crs=regions.crs
    )
    regions.set_geometry('polygon', inplace=True)

    roi_list = [
        ee.Geometry.Rectangle(region.polygon.bounds)
        for region in regions.itertuples(index=False)
    ]
    regions['roi'] = roi_list

    return


def rasterize_burned_areas(regions: gpd.GeoDataFrame, single_band_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling
    if not os.path.exists(single_band_folder):
        raise ValueError('Single Band folder does not exist!')

    for region in regions.itertuples(index=False):
        reference_files = glob.glob(f'{single_band_folder}/{region.name}_{region.bands[0]}*.tif')

        if not reference_files:
            raise FileNotFoundError(f'No reference file for region {region.name}!')

        reference_file = sorted(reference_files)[0]

        with rasterio.open(reference_file) as src:
            burned_area = rasterize(
                shapes=[(region.polygon,1)],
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

            with rasterio.open(f'{single_band_folder}/{region.name}_BURNED.tif', 'w', **profile) as dst:
                dst.write(burned_area, 1)
        region.bands.insert(0, 'BURNED')
    return


###################
# .TIF Management #
###################

def get_download_urls(regions:gpd.GeoDataFrame, single_band_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling for to large files and for bad requests
    os.makedirs(single_band_folder, exist_ok=True)
    csv_path = f'{single_band_folder}/URL_List.csv'

    if os.path.exists(csv_path):
        existing_df = pd.read_csv(csv_path)
    else:
        existing_df = pd.DataFrame(columns=['identifier', 'LatestUpdate', 'URLs'])

    new_dfs = []

    for region in regions.itertuples(index=False):

        if not region.bands:
            continue

        proj_info = (
            region.image.select(region.bands[0]).projection()
            .atScale(meters=region.scale).getInfo()
        )

        urls = [
            region.image.getDownloadUrl({
                'bands': [band],
                'region': region.roi,
                'crs': proj_info['crs'],
                'crs_transform': proj_info['transform'],
                'format': 'GEO_TIFF'
            })
            for band in region.bands
        ]

        ids = [f'{region.name}_{band}' for band in region.bands]
        latest_update = [pd.Timestamp.now().strftime('%Y-%m-%d %X')]*len(region.bands)

        new_dfs.append(
            pd.DataFrame({
                'identifier': ids,
                'LatestUpdate': latest_update,
                'URLs': urls
            })
        )

    df = pd.concat([existing_df, *new_dfs], ignore_index=True)

    df['LatestUpdate'] = pd.to_datetime(df['LatestUpdate'])

    df = (
        df.sort_values(by=['LatestUpdate'])
        .drop_duplicates(subset=['identifier'], keep='last')
        .reset_index(drop=True)
    )

    df.to_csv(csv_path, index=False)
    return


def download_single_band_tif(single_band_folder: str):
    # TODO: needs documentation
    # TODO: needs Error handling
    max_url_age = 12
    csv_path = f'{single_band_folder}/URL_List.csv'

    if not os.path.exists(single_band_folder):
        raise ValueError('Single band folder does not exist!')
    if not os.path.exists(f'{single_band_folder}/URL_List.csv'):
        raise ValueError('URL_List.csv does not exist!')

    df = pd.read_csv(csv_path)

    df['LatestUpdate'] = pd.to_datetime(df['LatestUpdate'])
    max_age = pd.Timestamp.now() - pd.Timedelta(hours=max_url_age)
    valid_df = df[df['LatestUpdate'] > max_age]
    old_df = df[df['LatestUpdate'] <= max_age]

    failed_downloads = [
        {
            'identifier': row.identifier,
            'reason': 'URL expired',
            'response_code': None,
            'error': {'message': f'URL older than {max_url_age} hours'},
        }
        for row in old_df.itertuples(index=False)
    ]

    for row in valid_df.itertuples(index=False):
        output_path = f'{single_band_folder}/{row.identifier}.tif'

        try:
            response = requests.get(str(row.URLs))

            if response.status_code != 200:
                try:
                    error = response.json().get('error', {})
                except ValueError:
                    error = {'message': response.text[:500]}

                failed_downloads.append({
                    'identifier': row.identifier,
                    'reason': 'Failed Download',
                    'response_code': response.status_code,
                    'error': error,
                })
                continue


            # write response to TIF and set NoData=None
            with MemoryFile(response.content) as memfile:
                with memfile.open() as src:
                    profile = src.profile.copy()
                    profile.update(nodata=None)
                    with rasterio.open(output_path, 'w', **profile) as dst:
                        dst.write(src.read())

        except Exception as e:
            failed_downloads.append({
                'identifier': row.identifier,
                'reason': 'Exception',
                'response_code': None,
                'error': {'message': str(e)},
            })
            continue

    failed_downloads = pd.DataFrame(failed_downloads, columns=['identifier', 'reason', 'response_code', 'error'])

    if not failed_downloads.empty:
        # Log all Failed Downloads
        failed_downloads.to_csv(f'{single_band_folder}/Failed_Downloads.csv', index=False)
        print(f'{len(failed_downloads)} Failed Downloads: Info was saved to {single_band_folder}/Failed_Downloads.csv')
        if not old_df.empty:
            print(f'{len(old_df)} out of {len(failed_downloads)} removed because they were older than {max_url_age} hours!')

        # drop all invalid Entries from URL_List.csv
        df = valid_df[~valid_df['identifier'].isin(failed_downloads['identifier'])]
        df.to_csv(csv_path, index=False)
    return


def create_multiband_tiff(regions: gpd.GeoDataFrame, single_band_folder: str, multiband_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling
    for region in regions.itertuples(index=False):
        band_names = [translate_band_name(name) for name in region.bands]

        input_files = [
            (f'{single_band_folder}/{region.name}_{region.bands[i]}.tif', band_names[i])
            for i in range(len(region.bands))
        ]
        output_path = f'{multiband_folder}/{region.name}_multiband.tif'

        if not os.path.exists(single_band_folder):
            raise ValueError('Single Band folder does not exist!')
        if not os.path.exists(multiband_folder):
            os.makedirs(multiband_folder)

        if input_files[0][1] == 'BURNED' and len(input_files) > 1:
            reference_file = input_files[1][0]
        else:
            reference_file = input_files[0][0]

        with rasterio.open(reference_file) as src0:
            profile = src0.profile.copy()

            profile.update(driver='GTiff', count=len(input_files), nodata=None)

            with rasterio.open(output_path, 'w', **profile) as dst:
                for i, (band_file, band_name) in enumerate(input_files, start=1):
                    with rasterio.open(band_file) as src:
                        assert src.width == src0.width
                        assert src.height == src0.height
                        dst.write(src.read(1), i)
                    dst.set_band_description(i, band_name)
    return


def extract_numpy_array(regions: gpd.GeoDataFrame, multiband_folder: str, numpy_folder: str):
    # TODO: needs documentation
    # TODO: needs error handling

    for region in regions.itertuples(index=False):
        input_path = f'{multiband_folder}/{region.name}_multiband.tif'
        output_path = f'{numpy_folder}/{region.name}_data_cube.npy'

        if not os.path.exists(multiband_folder):
            raise ValueError('Multiband folder does not exist!')
        if not os.path.exists(numpy_folder):
            os.makedirs(numpy_folder)

        with rasterio.open(input_path) as src:
            data = src.read()

        np.save(output_path, data)

    return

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

    ##### bands to get TIFs and NumPy data for #####
    bands = ['B2', 'B3', 'B4']
    ## currently available bands #####
    ## ['B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B8A', 'B9', 'B11', 'B12', 'NDVI', 'NDWI', 'ELEVATION', 'SLOPE', 'ASPECT', 'LAND_COVER']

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

    ##### Processing #####

    init_earth_engine()

    regions = get_region_info_from_file(regions_of_interest_file)
    regions['bands'] = [bands.copy() for _ in range(len(regions))]

    # TODO: Might have to check if more polygons (within a time frame are in the bbox of the selected polygon
    # TODO: and then merge them together, see the Madrid Problem
    get_poi_polygon_info(
        effis_folder=effis_dir,
        regions=regions,
    )

    get_monthly_intervals(
        regions=regions,
        months=5
    )

    create_multiband_images(
        regions=regions,
    )

    get_download_urls(
        regions=regions,
        single_band_folder=single_band_dir
    )

    download_single_band_tif(
        single_band_folder=single_band_dir
    )

    rasterize_burned_areas(
        regions=regions,
        single_band_folder=single_band_dir,
    )

    create_multiband_tiff(
        regions=regions,
        single_band_folder=single_band_dir,
        multiband_folder=multiband_dir
    )

    extract_numpy_array(
        regions=regions,
        multiband_folder=multiband_dir,
        numpy_folder=numpy_dir
    )

    return



if __name__ == '__main__':
    main()
