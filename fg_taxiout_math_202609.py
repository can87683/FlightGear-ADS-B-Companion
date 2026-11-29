#!/usr/bin/env python3
# fg_taxiout_math.py
# Copyright Su Nie | BSD-3C License | https://github.com/can87683

"""
pip install customtkinter setproctitle
"""

import os
import sys
import setproctitle
setproctitle.setproctitle(os.path.basename(sys.argv[0]))

import customtkinter as ctk
import configparser
import json
import urllib.request
import math
import webbrowser
import csv
import threading
import tkinter


class ADSBSource:
    SOURCES = {
        "ADSB.lol": {
            "url": "https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{dist}",
            "ac_list_path": "ac", "referer": "https://adsb.lol/",
        },
        "ADS-B.fi": {
            "url": "https://globe.adsb.fi/virtualradar/data/aircraft.json?lat={lat}&lng={lon}&fDstL=0&fDstU={dist}",
            "ac_list_path": "acList", "referer": "https://globe.adsb.fi/",
        },
        "ADS-B Exchange": {
            "url": "https://globe.adsbexchange.com/virtualradar/data/aircraft.json?lat={lat}&lng={lon}&fDstL=0&fDstU={dist}",
            "ac_list_path": "acList", "referer": "https://globe.adsbexchange.com/",
        }
    }


class AirportDB:

    AIRPORTS_FILE = "airports.csv"
    COUNTRIES_FILE = "countries.csv"
    SNIFF_BYTES = 2048
    SNIFF_DELIMITERS = ",\t"
    ENCODING = "utf-8"

    def __init__(self, data_dir):
        self.airports = {}
        self.countries = {}

        airports_path = os.path.join(data_dir, self.AIRPORTS_FILE)
        with open(airports_path, "r", encoding=self.ENCODING) as f:
            sample = f.read(self.SNIFF_BYTES)
            f.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=self.SNIFF_DELIMITERS)
            reader = csv.DictReader(f, dialect=dialect)
            for row in reader:
                lat = float(row["latitude_deg"])
                lon = float(row["longitude_deg"])
                elev_str = row.get("elevation_ft", "")
                elev = float(elev_str) if elev_str.strip() else 0.0

                airport_info = {
                    "name": row["name"],
                    "municipality": row.get("municipality", ""),
                    "iso_country": row.get("iso_country", ""),
                    "lat": lat,
                    "lon": lon,
                    "elev": elev
                }

                codes = {
                    row.get("ident", ""),
                    row.get("icao_code", ""),
                    row.get("gps_code", ""),
                    row.get("local_code", ""),
                    row.get("iata_code", "")
                }
                for code in codes:
                    if code and code.strip():
                        self.airports[code.strip().upper()] = airport_info

        countries_path = os.path.join(data_dir, self.COUNTRIES_FILE)
        with open(countries_path, "r", encoding=self.ENCODING) as f:
            sample = f.read(self.SNIFF_BYTES)
            f.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=self.SNIFF_DELIMITERS)
            reader = csv.DictReader(f, dialect=dialect)
            for row in reader:
                code = row["code"].strip().upper()
                self.countries[code] = row["name"]

    def get(self, icao):
        info = self.airports[icao.upper()]
        country_name = self.countries.get(info["iso_country"], info["iso_country"])
        return {
            "lat": info["lat"],
            "lon": info["lon"],
            "elev": info["elev"],
            "name": info["name"],
            "municipality": info["municipality"],
            "country": country_name
        }


class TaxiOutCompute:

    DEFAULT_RADIUS_NM = 5
    DEFAULT_SOURCE = "ADSB.lol"
    OPERATORS_FILE = "operators.csv"
    SNIFF_BYTES = 2048
    SNIFF_DELIMITERS = ",\t"
    ENCODING = "utf-8"
    HTTP_TIMEOUT_S = 10
    USER_AGENT = "Mozilla 5.0"
    EARTH_RADIUS_NM = 3440.065
    AIR_AGL_FT = 200
    SLOW_GS_KT = 5
    QUEUE_DIST_NM = 0.5
    DEPART_GS_KT = 80
    CALLSIGN_LEN = 8
    OPERATOR_LEN = 30
    TYPE_LEN = 5
    PREFIX_LEN = 3

    def __init__(self, airport_db, icao, radius_nm=DEFAULT_RADIUS_NM, adsb_source=DEFAULT_SOURCE):
        self.db = airport_db
        self.icao = icao
        self.radius_nm = radius_nm
        self.adsb_source = adsb_source
        self.info = self.db.get(icao)
        self.lat = self.info["lat"]
        self.lon = self.info["lon"]
        self.elev = self.info["elev"]

        self.operators = {}
        ops_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), self.OPERATORS_FILE)
        if os.path.exists(ops_path):
            with open(ops_path, "r", encoding=self.ENCODING) as f:
                sample = f.read(self.SNIFF_BYTES)
                f.seek(0)
                dialect = csv.Sniffer().sniff(sample, delimiters=self.SNIFF_DELIMITERS)
                reader = csv.DictReader(f, dialect=dialect)
                for row in reader:
                    prefix = row.get("prefix", "").strip().upper()
                    if prefix:
                        self.operators[prefix] = row.get("operator", "").strip()

    def fetch_adsb(self):
        source_info = ADSBSource.SOURCES.get(self.adsb_source, ADSBSource.SOURCES[self.DEFAULT_SOURCE])
        url = source_info["url"].format(lat=self.lat, lon=self.lon, dist=self.radius_nm)
        req = urllib.request.Request(url, headers={"User-Agent": self.USER_AGENT, "Referer": source_info["referer"]})
        with urllib.request.urlopen(req, timeout=self.HTTP_TIMEOUT_S) as r:
            return json.loads(r.read().decode()).get(source_info["ac_list_path"], [])

    def haversine_nm(self, lat2, lon2):
        dlat = math.radians(lat2 - self.lat)
        dlon = math.radians(lon2 - self.lon)
        a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(self.lat)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
        return self.EARTH_RADIUS_NM * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    def get_state(self, gs, alt_agl, dist_nm):
        if alt_agl > self.AIR_AGL_FT: return "AIR"
        if gs <= self.SLOW_GS_KT and dist_nm <= self.QUEUE_DIST_NM: return "QUEUE"
        if gs <= self.SLOW_GS_KT: return "GATE"
        if gs > self.DEPART_GS_KT: return "DEPART"
        return "TAXI"

    def process_surface(self, raw_data):
        surface = []
        type_cnt = {}
        for ac in raw_data:
            la, lo = ac.get("lat"), ac.get("lon")
            if la is None or lo is None: continue
            dist = self.haversine_nm(la, lo)
            if dist > self.radius_nm: continue

            gs = ac.get("gs") or 0
            alt_raw = ac.get("alt_baro", 0)
            alt = 0 if alt_raw == "ground" else int(alt_raw)
            alt_agl = alt - self.elev

            st = self.get_state(gs, alt_agl, dist)
            if st == "AIR": continue

            atype = ac.get("t") or "----"
            cs = (ac.get("flight") or "------").strip()
            prefix = cs[:self.PREFIX_LEN] if len(cs) >= self.PREFIX_LEN else cs
            op_name = self.operators.get(prefix, prefix)

            surface.append({"cs": cs[:self.CALLSIGN_LEN], "op": op_name[:self.OPERATOR_LEN], "tp": atype[:self.TYPE_LEN], "st": st, "gs": round(gs), "dist": round(dist, 1), "alt": alt})
            type_cnt[atype] = type_cnt.get(atype, 0) + 1

        return sorted(surface, key=lambda x: x["dist"]), type_cnt


class TaxiOutMathPredictor:

    UTOT_MIN = 6.0
    QUEUE_WEIGHT = 1.2
    TAXI_WEIGHT = 0.3

    def __init__(self, airport_db):
        self.db = airport_db

    def predict(self, queuing, taxiing, total_surface):
        utot = self.UTOT_MIN
        delay = round(queuing * self.QUEUE_WEIGHT + taxiing * self.TAXI_WEIGHT, 1)
        total_pred = round(utot + delay, 1)
        return total_pred, utot, delay


class TaxiOutGUI:

    INI_FILE = os.path.splitext(os.path.abspath(sys.argv[0]))[0] + ".ini"

    DEFAULT_ICAO = "CYVR"
    DEFAULT_SOURCE = "ADSB.lol"
    REFRESH_MS = 60000
    TITLE = "ICAO TaxiOut Predictor 202609"
    WIN_W = 640
    WIN_H = 720
    ALPHA = 0.98
    FONT_FAMILY = "Consolas"
    FONT_SIZE = 12
    EXIT_W = 280
    EXIT_H = 100
    EXIT_DX = 180
    EXIT_DY = 420

    C_BG = "#0a160a"
    C_PNL = "#0d1f0d"
    C_LIME = "#00FF00"
    C_DIM = "#005500"
    C_AMB = "#ffb000"
    C_RED = "#ff3333"
    C_CYN = "#00d4ff"
    C_WHT = "#c0ffc0"
    C_YLW = "#FFFF00"

    def __init__(self):
        self.data_dir = os.path.dirname(os.path.abspath(__file__))
        self.ini_path = os.path.join(self.data_dir, self.INI_FILE)
        self.cfg = configparser.ConfigParser()
        self.cfg.read(self.ini_path)

        self.airport_db = AirportDB(self.data_dir)

        self.icao = self.cfg.get("settings", "icao", fallback=self.DEFAULT_ICAO).upper()
        self.adsb_source = self.DEFAULT_SOURCE

        self.compute = TaxiOutCompute(self.airport_db, self.icao, adsb_source=self.adsb_source)
        self.math_predictor = TaxiOutMathPredictor(self.airport_db)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        self.root = ctk.CTk()
        self.root.title(self.TITLE)
        self.root.geometry(f"{self.WIN_W}x{self.WIN_H}")
        self.root.resizable(False, False)
        self.root.configure(fg_color=self.C_BG)
        self.root.attributes("-alpha", self.ALPHA)

        sx = self.cfg.get("window", "x", fallback=None)
        sy = self.cfg.get("window", "y", fallback=None)
        if sx and sy:
            self.root.geometry(f"{self.WIN_W}x{self.WIN_H}+{sx}+{sy}")

        self.root.protocol("WM_DELETE_WINDOW", self._confirm_exit)
        self._build()
        self._set_icao()
        self._tick()
        self.root.mainloop()

    def _build(self):
        F = ctk.CTkFont
        self.f12 = F(family=self.FONT_FAMILY, size=self.FONT_SIZE)

        ctk.CTkLabel(self.root, text="Copyright Su Nie | BSD-3C License | https://github.com/can87683",
            font=self.f12,
            text_color=self.C_YLW).pack(fill="x", pady=(4, 2))

        topF = ctk.CTkFrame(self.root, fg_color=self.C_PNL, border_width=1, border_color=self.C_DIM, height=38)
        topF.pack(fill="x", padx=1, pady=(2, 1)); topF.pack_propagate(False)
        ctk.CTkButton(topF, text="OPENSKY", width=72, font=self.f12, fg_color=self.C_DIM, text_color=self.C_CYN, command=self._open_opensky).pack(side="left", padx=1)
        ctk.CTkButton(topF, text="OURAIRPORTS", width=90, font=self.f12, fg_color=self.C_DIM, text_color=self.C_CYN, command=self._open_ourairports).pack(side="left", padx=1)
        ctk.CTkLabel(topF, text="update airports.csv; put in the same folder here", font=self.f12, text_color=self.C_WHT).pack(side="left", padx=1)

        iF = ctk.CTkFrame(self.root, fg_color=self.C_PNL, border_width=1, border_color=self.C_DIM, height=38)
        iF.pack(fill="x", padx=1, pady=1); iF.pack_propagate(False)

        ctk.CTkLabel(iF, text="ADS-B:", font=self.f12, text_color=self.C_AMB).pack(side="left", padx=(6, 2))
        self.adsb_source_var = tkinter.StringVar(value=self.DEFAULT_SOURCE)
        self.cmb_adsb = ctk.CTkComboBox(iF, width=120, font=self.f12, values=list(ADSBSource.SOURCES.keys()), variable=self.adsb_source_var, command=self._update_adsb_source, fg_color=self.C_BG, text_color=self.C_LIME, border_color=self.C_DIM, dropdown_fg_color=self.C_PNL)
        self.cmb_adsb.pack(side="left", padx=1)

        ctk.CTkLabel(iF, text="ICAO:", font=self.f12, text_color=self.C_AMB).pack(side="left", padx=(10, 2))
        self.ent_icao = ctk.CTkEntry(iF, width=72, font=self.f12, fg_color=self.C_BG, text_color=self.C_LIME, border_color=self.C_DIM, border_width=1)
        self.ent_icao.insert(0, self.icao); self.ent_icao.pack(side="left", padx=1)
        self.ent_icao.bind("<Return>", self._set_icao)
        ctk.CTkButton(iF, text="SET", width=44, font=self.f12, fg_color=self.C_DIM, text_color=self.C_LIME, command=self._set_icao).pack(side="left", padx=1)

        self.lbl_status = ctk.CTkLabel(iF, text="IDLE", font=self.f12, text_color=self.C_DIM)
        self.lbl_status.pack(side="right", padx=1)

        infoF = ctk.CTkFrame(self.root, fg_color=self.C_PNL, border_width=1, border_color=self.C_DIM, height=24)
        infoF.pack(fill="x", padx=1, pady=1); infoF.pack_propagate(False)
        self.lbl_airport_info = ctk.CTkLabel(infoF, text="", font=self.f12, text_color=self.C_CYN, anchor="w")
        self.lbl_airport_info.pack(side="left", padx=1)

        pF = ctk.CTkFrame(self.root, fg_color=self.C_PNL, border_width=1, border_color=self.C_DIM, height=38)
        pF.pack(fill="x", padx=1, pady=1); pF.pack_propagate(False)
        ctk.CTkLabel(pF, text="PREDICTION:", font=self.f12, text_color=self.C_AMB).pack(side="left", padx=(6, 2))
        self.lbl_predict_result = ctk.CTkLabel(pF, text="TAXI-OUT: -- min | UTOT: -- | Delay: -- | Queue: --", font=self.f12, text_color=self.C_LIME)
        self.lbl_predict_result.pack(side="left", padx=10)
        ctk.CTkLabel(pF, text=f"{self.REFRESH_MS // 1000}s refresh", font=self.f12, text_color=self.C_DIM).pack(side="right", padx=1)

        self.lbl_count = ctk.CTkLabel(self.root, text="SURFACE AIRCRAFT: --", font=self.f12, text_color=self.C_CYN)
        self.lbl_count.pack(anchor="w", padx=10, pady=(2, 1))

        self._sep()

        hF = ctk.CTkFrame(self.root, fg_color=self.C_PNL, border_width=1, border_color=self.C_DIM, height=26)
        hF.pack(fill="x", padx=1); hF.pack_propagate(False)
        for txt, x in [("CALLSIGN", 6), ("TYPE", 100), ("OPERATOR", 160), ("STATE", 410), ("SPD", 470), ("DIST", 520), ("ALT", 580)]:
            ctk.CTkLabel(hF, text=txt, font=self.f12, text_color=self.C_AMB, anchor="w").place(x=x, y=2)

        self.scroll = ctk.CTkScrollableFrame(self.root, fg_color=self.C_BG, border_width=1, border_color=self.C_DIM, height=250, width=632)
        self.scroll.pack(fill="both", expand=True, padx=1, pady=1)

        self._sep()

        trF = ctk.CTkFrame(self.root, fg_color=self.C_PNL, border_width=1, border_color=self.C_DIM, height=120)
        trF.pack(fill="x", padx=1, pady=1); trF.pack_propagate(False)

        P = TaxiOutMathPredictor
        ctk.CTkLabel(trF, text="MATH-BASED PREDICTOR", font=self.f12, text_color=self.C_AMB).pack(pady=(4, 2))
        ctk.CTkLabel(trF, text="Uses pure mathematical heuristics for taxi-out time estimation.", font=self.f12, text_color=self.C_LIME).pack(pady=(2, 2))
        ctk.CTkLabel(trF, text=f"Formula: Total = UTOT ({P.UTOT_MIN} min) + (Queue * {P.QUEUE_WEIGHT}) + (Taxiing * {P.TAXI_WEIGHT}).", font=self.f12, text_color=self.C_CYN, wraplength=600).pack(pady=(2, 4))

    def _sep(self):
        s = ctk.CTkFrame(self.root, fg_color=self.C_DIM, height=1, border_width=0)
        s.pack(fill="x", padx=1, pady=1)

    def _confirm_exit(self):
        t = ctk.CTkToplevel(self.root)
        t.title("EXIT"); t.geometry(f"{self.EXIT_W}x{self.EXIT_H}"); t.resizable(False, False)
        t.configure(fg_color=self.C_PNL); t.attributes("-topmost", True); t.grab_set()
        t.geometry(f"{self.EXIT_W}x{self.EXIT_H}+{self.root.winfo_x() + self.EXIT_DX}+{self.root.winfo_y() + self.EXIT_DY}")
        ctk.CTkLabel(t, text="Confirm exit?", font=self.f12, text_color=self.C_AMB).pack(pady=(12, 8))
        bf = ctk.CTkFrame(t, fg_color="transparent"); bf.pack()
        ctk.CTkButton(bf, text="YES", width=70, font=self.f12, fg_color=self.C_RED, text_color=self.C_WHT, command=self._do_exit).pack(side="left", padx=1)
        ctk.CTkButton(bf, text="NO", width=70, font=self.f12, fg_color=self.C_DIM, text_color=self.C_LIME, command=t.destroy).pack(side="left", padx=1)

    def _do_exit(self):
        self.cfg["window"] = {"x": str(self.root.winfo_x()), "y": str(self.root.winfo_y())}
        self.cfg["settings"] = {"icao": self.icao}
        with open(self.ini_path, "w") as f:
            self.cfg.write(f)
        self.root.destroy()

    def _update_adsb_source(self, value):
        self.adsb_source = value
        self.compute.adsb_source = value

    def _set_icao(self, event=None):
        self.icao = self.ent_icao.get().strip().upper()
        self.ent_icao.delete(0, "end")
        self.ent_icao.insert(0, self.icao)
        self.adsb_source = self.adsb_source_var.get()
        self.compute = TaxiOutCompute(self.airport_db, self.icao, adsb_source=self.adsb_source)
        info = self.compute.info

        txt = f"{info['name']} | {info['municipality']}, {info['country']} | ELEV: {int(info['elev'])}ft"
        self.lbl_airport_info.configure(text=txt, text_color=self.C_CYN)
        self.lbl_status.configure(text="READY", text_color=self.C_LIME)

    def _open_ourairports(self):
        webbrowser.open("https://ourairports.com/data/")

    def _open_opensky(self):
        webbrowser.open("https://opensky-network.org/datasets/")

    def _tick(self):
        raw = self.compute.fetch_adsb()
        surface, type_cnt = self.compute.process_surface(raw)

        self.lbl_status.configure(text="LIVE", text_color=self.C_LIME)

        self.lbl_count.configure(text=f"SURFACE AIRCRAFT: {len(surface)}")

        for w in self.scroll.winfo_children(): w.destroy()

        sc_map = {"GATE": self.C_DIM, "TAXI": self.C_LIME, "QUEUE": self.C_AMB, "DEPART": self.C_RED}

        for i, ac in enumerate(surface):
            bg = self.C_BG if i % 2 == 0 else self.C_PNL
            row = ctk.CTkFrame(self.scroll, fg_color=bg, border_width=1, border_color=bg, height=24)
            row.pack(fill="x", pady=1); row.pack_propagate(False)
            sc = sc_map.get(ac["st"], self.C_WHT)
            for val, x in [(ac["cs"], 6), (ac["tp"], 100), (ac["op"], 160), (ac["st"], 410), (str(ac["gs"]), 470), (f"{ac['dist']}nm", 520), (str(ac["alt"]), 580)]:
                ctk.CTkLabel(row, text=val, font=self.f12, text_color=sc, anchor="w").place(x=x, y=1)

        if surface:
            queuing = sum(1 for a in surface if a["st"] == "QUEUE")
            taxiing = sum(1 for a in surface if a["st"] in ("TAXI", "QUEUE"))

            total_pred, utot, delay = self.math_predictor.predict(queuing, taxiing, len(surface))

            self.lbl_predict_result.configure(text=f"TAXI-OUT: {total_pred} min | UTOT: {utot} | Delay: {delay} | Queue: {queuing}", text_color=self.C_LIME)
        else:
            self.lbl_predict_result.configure(text="TAXI-OUT: NO DATA", text_color=self.C_AMB)

        self.root.after(self.REFRESH_MS, self._tick)


if __name__ == "__main__":
    TaxiOutGUI()