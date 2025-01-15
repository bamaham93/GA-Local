# GA-Local

Tools and information storage for use in a local network server on prem for Green Acres Outdoor Living.

# Inventory
This tool helps track inventory of shed that are to be ordered, are in transit, or are on premises and in-stock.
It will eventually include a calculator for putting together shed loads. In the meantime, it supplies the information
required for the webtools section to compare the website with sheds that are in stock, so that sheds are not missed when
listing them on the website. This section is at the heart of the application as it is currently configured. This section
also includes record keep by way of a page for sold sheds.

## Loads Builder
This tool resides within the Inventory app and is used to help put together truck loads that work well. It should be
such that an employee with minimal training can put together a reasonable truck load, with appropriate warnings when
things are not within normal limits. It will likely allow you to put together "impossible loads", so that any special
conditions need not be accounted for with coding for every possible edge case.
In the future, it may take the form of a [drag-and-drop UI](https://www.youtube.com/watch?v=V-f_yYKUJo8).

# Webtools
Compares the shed currently in stock with the sheds listed on the website. It will eventually compare the detail of each
shed with it's listing, to confirm colors, style, and other things for review as necessary.

Currently under development is a calendar formatter tool, to help with formatting calendar items per the requirements of
each part of the operation, e.g. Elk, Marietta, etc.

# Conditions
This includes iframes of the NWS and other weather information that may be useful in less than ideal conditions. It may
be eliminated, or changed greatly in subsequent revisions.

# Road Map

## Selenium
At some point, I may add a section that runs Selenium to automatically run certain tests on the Georgia Green Acres
website, or this may fit better as a stand-alone service.

## Conditions
It would make sense to me to add some feature to crunch numbers so that the important parts of the weather are brought
to the forefront. It may be on the level of adding some threshold at which that information is displayed, e.g.
visibility if it's below 1sm, or it may be something more sophisticated.

It will most likely display certain parts of the weather at all times, something like a 3-5 daty forecast.

## Email DB Backup periodically
I may use the [email system](https://docs.djangoproject.com/en/5.1/topics/email/) to email a backup of the sqlite DB
file as a backup.

## Release Notes

