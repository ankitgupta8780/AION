import requests
import re

html = requests.get('https://pollinations.ai/p/car').text
match = re.search(r'<meta property="og:image" content="(.*?)"', html)
if match:
    image_url = match.group(1)
    print("Found image URL:", image_url)
    img_resp = requests.get(image_url)
    print("Image size:", len(img_resp.content))
else:
    print("No image found in HTML")
