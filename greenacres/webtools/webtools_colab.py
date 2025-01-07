# @markdown Serial numbers with pictures and sold status
import re
from datetime import datetime
from io import BytesIO

import matplotlib.pyplot as plt
import requests
from PIL import Image
from bs4 import BeautifulSoup


def display_photo(url: str, headers):
    """
    """
    response = requests.get(url, headers=headers)
    img_data = response.content
    img = Image.open(BytesIO(img_data))
    plt.imshow(img)
    plt.axis('off')  # Hide the axis
    plt.show()


shed_list = []

headers = {
    'User-Agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36'
}

html_doc = requests.get('http://www.greenacresoutdoor.com/in-stock-sheds/', headers=headers)
soup = BeautifulSoup(html_doc.content, 'html.parser')

html_doc_1 = requests.get('https://www.greenacresoutdoor.com/clearance/#sheds', headers=headers)
soup_1 = BeautifulSoup(html_doc_1.content, 'html.parser')

sheds = soup.find_all('div', class_="container-image-and-badge")
# sheds1 = soup_1.find_all('div', class_="container-image-and-badge")
# sheds = sheds0 + sheds1


for shed in sheds:
    shed_img_link = shed.find('img')['src']
    badge = shed.find('span').text
    serial = re.search('LS\d\d\d\d\d\d', shed_img_link)
    description = shed.find('img')['alt'][0:-1]
    # shed_link = shed.find('href', class_='woocommerce-LoopProduct-link')
    this_shed = {
        'serial': serial.group(),
        'description': description,
        'status': badge,
        'img_link': shed_img_link,
        # 'shed_link': shed_link,
    }
    shed_list.append(this_shed)

sorted_shed_listing = sorted(shed_list, key=lambda k: k['serial'])

# print(shed_list[0]['img_link'])
# print(requests.get(shed_list[0]['img_link'], headers=headers))

# Time Stamps the last run so that we can know when to run it again.
print(f"Last Run:  {datetime.now()}")

for item in sorted_shed_listing:
    display_photo(item['img_link'], headers)
    print(item['serial'])
    print(item['description'])
    print(item['status'])
    # print(item['shed_link'])
    print('\n')
