import glob
import os
import re
from functools import lru_cache

import cv2
import numpy as np

# Horizon: the scenery (mountains, shoreline, buildings, trees) stays still and the sky doesn't. Edges that are
# in nearly every recent daylight photo of the same view are scenery; the horizon is the row where they start.
LOOKBACK_DAYS = 60   # how many days back to look for photos of the same view
SAME_VIEW = 0.6      # scenery fingerprints this alike (0-1) are the same camera view
STILL = 0.9          # an edge is scenery if it is in this share of the photos
MIN_PHOTOS = 3       # fewer photos of the view than this: no horizon (use hsv_score.json "sky")
MIN_SPAN = 30        # ...and from one day, they must span this many minutes: photos minutes apart share their
                     # clouds, which then look as still as the scenery (btv 2025-05-29 08_5m_post: 06/07/08,
                     # 10 min apart, put the line on a cloud band). A sunrise camera's morning spans 30 (0 to +30).
MAX_PHOTOS = 20      # the most recent photos of the view that are used
BELOW = 12           # rows (of 270) checked under an edge: land keeps having edges below the horizon,
DENSE = 0.22         # a cable, a mast top or a cloud band doesn't (this share of those rows must be edges)
W, H = 480, 270      # photos are shrunk to this size first
DARK = 55            # mean brightness (0-255) under which a photo is too dark to show scenery: pre-dawn shots
                     # are 40-47, the darkest dusk shots ~75 (the cameras brighten their exposure at dusk)


@lru_cache(maxsize=1000)
def scenery_edges(photo_file):
    """ The photo's edges (480x270), a fingerprint of its lower part and whether it is too dark to show
    scenery, or None if it can't be read. """

    img = cv2.imread(photo_file, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    small = cv2.GaussianBlur(cv2.resize(img, (W, H)), (3, 3), 0)

    # A pixel of camera shake shouldn't break an edge, so edges are thickened by one pixel.
    edges = cv2.dilate(cv2.Canny(small, 30, 90), np.ones((3, 3), np.uint8)) > 0

    # Fingerprint: edge strength of the lower 60% (the scenery), like ai_analysis/views.py.
    lower = cv2.resize(img[int(img.shape[0] * 0.4):], (48, 18), interpolation=cv2.INTER_AREA).astype(float)
    fp = np.hypot(np.diff(lower, axis=1)[:-1], np.diff(lower, axis=0)[:, :-1]).ravel()
    fp -= fp.mean()
    size = np.linalg.norm(fp)
    if size < 1e-6:
        return None  # a black or blank frame
    return edges, fp / size, float(small.mean()) < DARK


def minutes(photo_file):
    """ Minutes from sunset/sunrise, from the label: 01_2h_pre -120, 07_sunset 0, 13_4m_pre_best -4, 08_5m_post 5. """

    name = os.path.basename(photo_file)
    found = re.match(r"\d+_(\d+)(h|hr|m)_(pre|post)", name)
    if not found:
        return 0  # 07_sunset / 07_sunrise
    n = int(found.group(1)) * (60 if found.group(2).startswith("h") else 1)
    return -n if found.group(3) == "pre" else n


def daylight_photos(day_folder, sunrise):
    """ The day's photos taken in daylight: at and after sunrise (sunrise cameras), else before and at sunset. """

    photos = sorted(glob.glob(os.path.join(day_folder, "*.jpg")))
    if sunrise:
        keep = ("07", "08", "09", "10")
    else:
        keep = ("01", "02", "03", "04", "05", "06", "07")
    return [p for p in photos if os.path.basename(p)[:2] in keep]


def find_horizon(photo_file):

    """ Share of the photo's height (0-1) where the sky ends, or None if it can't be found.
    Uses this photo plus recent daylight photos of the same camera that show the same view. """

    this = scenery_edges(photo_file)
    if this is None:
        return None

    # Photo folders are .../<camera>/<year>/<month>/<day>/, so the camera's recent days are the last
    # few day folders up to and including this photo's.
    camera_folder = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(photo_file))))
    day_folders = sorted(glob.glob(os.path.join(camera_folder, "*", "*", "*")))
    today = day_folders.index(os.path.dirname(photo_file)) if os.path.dirname(photo_file) in day_folders else len(day_folders) - 1
    recent = day_folders[max(0, today - LOOKBACK_DAYS):today + 1]

    # A sunrise camera, from its other days: on the morning itself the pre-dawn shots are taken before
    # 07_sunrise exists, and they are dark (deciding from today's folder alone counted them as daylight
    # and found a horizon in the town lights).
    sunrise = any(glob.glob(os.path.join(day_folder, "07_sunrise*.jpg")) for day_folder in recent)

    # Dark photos don't vote: their only edges are lights, not the scenery's outline.
    same_view = [] if this[2] else [this[0]]
    taken = [] if this[2] else [(os.path.normpath(os.path.dirname(photo_file)), minutes(photo_file))]
    for day_folder in reversed(recent):
        for other in reversed(daylight_photos(day_folder, sunrise)):
            if other == photo_file or len(same_view) >= MAX_PHOTOS:
                continue
            found = scenery_edges(other)
            if found is not None and not found[2] and float(found[1] @ this[1]) >= SAME_VIEW:
                same_view.append(found[0])
                taken.append((os.path.normpath(day_folder), minutes(other)))

    one_evening = len({day for day, _ in taken}) == 1
    span = max(m for _, m in taken) - min(m for _, m in taken) if taken else 0
    if len(same_view) < MIN_PHOTOS or (one_evening and span < MIN_SPAN):
        return None

    # Scenery: edges in nearly every photo. For each column, the highest scenery edge that has more scenery
    # under it (skipping the top 10%, where cameras print their name and the time); the horizon is one flat
    # row at the 45th percentile of those, so a tree or a flagpole poking up doesn't lift it.
    scenery = np.mean(same_view, axis=0) >= STILL
    tops = []
    for x in range(0, W, 4):
        column = scenery[:, x]
        top = H
        for y in np.flatnonzero(column[int(H * 0.1):]) + int(H * 0.1):
            if column[y:y + BELOW].mean() >= DENSE:
                top = y
                break
        tops.append(top)
    horizon = np.percentile(tops, 45) / H

    if horizon >= 0.8:
        return None  # no scenery found
    return float(horizon)
