# @markdown Serial numbers with pictures and sold status
import re
from io import BytesIO

import matplotlib.pyplot as plt
import requests
from bs4 import BeautifulSoup
from PIL import Image


def display_photo(url: str, headers):
    """ """
    response = requests.get(url, headers=headers)
    img_data = response.content
    img = Image.open(BytesIO(img_data))
    plt.imshow(img)
    plt.axis("off")  # Hide the axis
    plt.show()


def run() -> list:
    """
    :return:
    """
    shed_list = []

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36"
        )
    }

    html_doc = requests.get(
        "http://www.greenacresoutdoor.com/in-stock-sheds/", headers=headers
    )
    soup = BeautifulSoup(html_doc.content, "html.parser")

    sheds = soup.find_all("div", class_="container-image-and-badge")

    for shed in sheds:
        shed_img_link = shed.find("img")["src"]
        badge = shed.find("span").text
        serial = re.search(r"LS\d{6}", shed_img_link)
        description = shed.find("img")["alt"][0:-1]
        url_elem = shed.find_parent("a", class_="woocommerce-LoopProduct-link")
        shed_url = url_elem["href"] if url_elem else None
        this_shed = {
            "serial": serial.group(),
            "description": description,
            "status": badge,
            "img_link": shed_img_link,
            "url": shed_url,
        }
        shed_list.append(this_shed)

    sorted_shed_listing = sorted(shed_list, key=lambda k: k["serial"])
    return sorted_shed_listing


if __name__ == "__main__":
    run()
