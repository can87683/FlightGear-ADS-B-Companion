Copyright © SU Nie
All Rights Reserved

For features or bugs 
Email can87683 at gmail dot com

# FlightGear ADS-B Companion

# FlightGear 3D Airspace

# FlightGear ICAO TaxiOut Predictor

# Recommended: Debian 12; FlighGear AppImage version

# Setup

- this first full source release is a compelte restructured/rewritten stack

- target referece version is FlightGear 2024.1.7

- download and unzip fg_adsb_companion.zip

- In FlightGear Lanucher, add this unzippped folder containing all files in fg_adsb_companion.zip as an add-on

- launch FlightGear, everything is initiated already

- All ADS-B injected planes have yellow text labels on top

- ADS-B planes do not show up continuously because ADS-B data is refreshed every 20 seconds to stay unblocked by source provider

- run external fg_adsb_companion.py and fg_3d_airspace.py in any venv, and click on Telnet connect toggle

- or run any linux binary provided in releases

- users can use nuitka_compile.py to generate Windows .exe files from fg_3d_airspace.py and fg_adsb_companion.py, if direct running scripts in .venv is not preferred
