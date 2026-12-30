# %%

import os
import sys
import glob
import cv2
import numpy as np
from matplotlib import pyplot as plt
import importlib

# Add the parent directory to path for imports
project_root = os.path.dirname(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import sunset_code.helpers.sunset_process
importlib.reload(sunset_code.helpers.sunset_process)

from sunset_code.helpers.sunset_process import CONFIG, rank_sunset, sky_height


def draw_overlay(frame, camera=None):
    """Debug view only, not used by the pipeline: the photo with the counted sky pixels painted in
    (red, orange, pink, yellow) and the coverage of each written on it."""
    img = cv2.imread(frame)
    sky_image = img[:sky_height(img, camera)]
    bot_image = img[sky_height(img, camera):]
    hsv = cv2.cvtColor(sky_image, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:,:,0], hsv[:,:,1], hsv[:,:,2]
    paint = {"red": (0, 0, 255), "orange": (0, 140, 255), "pink": (255, 0, 255), "yellow": (0, 255, 255)}
    out, texts, bg_colors = sky_image, [], []
    for color, band in CONFIG["bands"].items():
        mask = (h >= band["hue"][0]) & (h <= band["hue"][1]) & (s >= band["sat_min"]) & (v >= band["val_min"])
        out = opacity_overlay(out, mask, color=paint[color], opacity=0.5)
        texts.append(f"{color.title()}: {np.count_nonzero(mask) / img[:, :, 0].size:.2%}")
        bg_colors.append(paint[color])
    return put_text_with_opacity_bg(np.vstack((out, bot_image)), texts, bg_colors)

def opacity_overlay(image, mask, color=(0, 0, 255), opacity=0.5):
    overlay = image.copy()
    mask_bool = mask.astype(bool)
    color_arr = np.array(color, dtype=np.float32)
    
    overlay[mask_bool] = (opacity * color_arr + (1 - opacity) * overlay[mask_bool]).astype(np.uint8)
    
    return overlay
def put_text_with_opacity_bg(image, texts,  bg_colors, position=(5, 50),font_scale=1.55, thickness=3, 
                             line_spacing=31, bg_opacity=0.4,):
   
    img = image.copy()
    x, y = position
    font=cv2.FONT_HERSHEY_COMPLEX_SMALL
    text_color=(255, 255, 255)

    for i, text in enumerate(texts):
        (text_w, text_h), baseline = cv2.getTextSize(text, font, font_scale, thickness)
        y_pos = y + i * (text_h + line_spacing)
        
        # Define mask for background rectangle region
        top_left = (x - 5, y_pos - text_h - baseline - 5)
        bottom_right = (x + text_w + 5, y_pos + baseline + 5)
        
        # Create mask of zeros with same shape as image, single channel
        mask = np.zeros(img.shape[:2], dtype=bool)
        mask[top_left[1]:bottom_right[1], top_left[0]:bottom_right[0]] = True
        
        # Apply semi-transparent background using your opacity_overlay function
        img = opacity_overlay(img, mask, color=bg_colors[i], opacity=bg_opacity)
        
        # Draw the text on top
        cv2.putText(img, text, (x, y_pos), font, font_scale, text_color, thickness, cv2.LINE_AA)
        
    return img



#LOWER
sunset_root1 = "/home/dlavoie/Pictures/sunset_images/btv_echo_cam/2025/12*/12-02-2025"
sunset_root = "/home/dlavoie/Pictures/sunset_images/btv_echo_cam/2025/12*/12-18-2025"

#HIGHER
sunset_root2 = "/home/dlavoie/Pictures/sunset_images/btv_echo_cam/2025/05*/05-16-2025"
#INclude #08 #09 #10

pattern = [
    # os.path.join(sunset_root, "**", "04*.jpg"),
    os.path.join(sunset_root, "**", "07*.jpg")
    # os.path.join(sunset_root, "**", "08*.jpg"),
    # os.path.join(sunset_root, "**", "09*.jpg"),
    # os.path.join(sunset_root, "**", "10*.jpg"),
]


# pattern = "/home/dlavoie/Documents/01_PYTHON/SERVICES/EXAMPLE_IMAGES/*.jpg"
for pattern in pattern:
    for img_path in glob.glob(pattern, recursive=True):

        score, fields, hist = rank_sunset(img_path)
        name = os.path.basename(img_path).split('.')[0]
        print(name, score, fields)

        final_txt_img = draw_overlay(img_path)
        plt.imshow(cv2.cvtColor(final_txt_img, cv2.COLOR_BGR2RGB))
        plt.title(f"{name} \nScore: {score}/100")
        plt.axis('off')
        plt.show()

        #show hsv
        fig_hist, ax_hist = plt.subplots(figsize=(10,5))
        x_h = np.arange(180)
        x_sv = np.arange(256)

        ax_hist.fill_between(x_h, hist["hue"], color='r', alpha=0.4, label="Hue")
        ax_hist.fill_between(x_sv, hist["saturation"], color='g', alpha=0.3, label="Saturation")
        ax_hist.fill_between(x_sv, hist["value"], color='b', alpha=0.2, label="Value")

        ax_hist.plot(hist["hue"], color='r', alpha=0.5)
        ax_hist.plot(hist["saturation"], color='g', alpha=0.5)
        ax_hist.plot(hist["value"], color='b', alpha=0.5)

        ax_hist.set_title(f"{name} — HSV Histograms", fontsize=14)
        ax_hist.set_xlabel("Value", fontsize=12)
        ax_hist.set_ylabel("Share of sky", fontsize=12)
        ax_hist.set_xlim(0, 255)
        ax_hist.grid(alpha=0.7)
        ax_hist.legend()

        ax_hist.set_xticks(np.arange(0, 256, 25))
        plt.tight_layout(pad=0.1)
        plt.show()








# %%
