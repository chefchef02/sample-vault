"""Google Drive yükleme + Google Sheets arayüzü (OAuth)."""
from __future__ import annotations

import functools
import json
import re
import socket
import threading
from pathlib import Path

from . import config
from .models import Sample


_GOOGLE_API_DOMAINS = ("googleapis.com", "google.com", "googleusercontent.com")


def _is_google_api_host(host) -> bool:
    if isinstance(host, bytes):
        try:
            host = host.decode("ascii")
        except UnicodeDecodeError:
            return False
    if not isinstance(host, str):
        return False
    h = host.strip().rstrip(".").lower()
    return any(h == d or h.endswith("." + d) for d in _GOOGLE_API_DOMAINS)


def _prefer_ipv4() -> None:
    """Bazı ağlarda IPv6 adresi döner ama bağlanmaz; httplib2 zaman aşımında IPv4'e geçmeden hata verir.
    IPv4 önceliğini yalnızca Google API alan adlarına uygula; YouTube istekleri sistem varsayılanında kalsın."""
    original = socket.getaddrinfo
    if getattr(original, "_ipv4_first", False):
        return

    def ordered(host, *args, **kwargs):
        res = original(host, *args, **kwargs)
        if _is_google_api_host(host):
            return sorted(res, key=lambda r: r[0] != socket.AF_INET)
        return res

    ordered._ipv4_first = True
    socket.getaddrinfo = ordered


_prefer_ipv4()

# Yalnızca uygulamanın kendi oluşturduğu dosyalara erişim (Drive + Sheets API için yeterli, "hassas" kapsam yok)
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"
LAST_ROW = 2000  # biçimlendirme/doğrulama bu satıra kadar uygulanır
NVIS = 9   # görünen sütunlar (A..I)
NCOL = 13  # + gizli yardımcılar (J..M)

# Tema: Teenage Engineering tarzı krem zemin + mono font + turuncu vurgu, küçük Japon dokunuşları
BG = "#E9E4D6"
INK = "#1C1C1A"
LINE = "#C9C2AE"
ACCENT = "#E0480F"
FONT = "Space Mono"
# Ana tür başına döngüyle atanan sönük (muted) tonlar
PASTELS = ["#D3DCC8", "#E6D3B3", "#CFDCE3", "#E8CDC2", "#DAD3E6", "#EADFA6",
           "#C6DDD5", "#E5C8B0", "#D8D5C6", "#D7E2BD", "#E2C6D3", "#C9D3E8"]


def _col(i: int) -> str:
    """0 -> A, 8 -> I, 12 -> M"""
    return chr(ord("A") + i)


def _locked(fn):
    """Aynı Google istemcisini birden çok iş parçacığı (arayüz/kütüphane/işlem) güvenle kullansın."""
    @functools.wraps(fn)
    def wrapper(self, *a, **k):
        with self.lock:
            return fn(self, *a, **k)
    return wrapper


def _rgb(hex_color: str) -> dict:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return {"red": r, "green": g, "blue": b}


def _esc(name: str) -> str:
    return name.replace("\\", "\\\\").replace("'", "\\'")


class State:
    """Küçük kalıcı durum: sheet id, tam şarkı linkleri, tür renkleri."""

    def __init__(self) -> None:
        try:
            self.data = json.loads(config.STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        for k in ("fulls", "genre_colors"):
            self.data.setdefault(k, {})

    def save(self) -> None:
        config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        config.STATE_FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")


class Google:
    def __init__(self, state: State) -> None:
        from googleapiclient.discovery import build

        self.state = state
        self.lock = threading.RLock()
        creds = self._auth()
        self.drive = build("drive", "v3", credentials=creds, cache_discovery=False)
        self.sheets = build("sheets", "v4", credentials=creds, cache_discovery=False)

    @staticmethod
    def signed_in() -> bool:
        return config.TOKEN_FILE.exists()

    @staticmethod
    def available() -> bool:
        return config.credentials_file() is not None

    @staticmethod
    def _auth():
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds = None
        if config.TOKEN_FILE.exists():
            creds = Credentials.from_authorized_user_file(str(config.TOKEN_FILE), SCOPES)
        if creds and creds.valid:
            return creds
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None
        if not creds or not creds.valid:
            cred_file = config.credentials_file()
            if not cred_file:
                raise RuntimeError("credentials.json bulunamadı (README'deki Google kurulumuna bak).")
            flow = InstalledAppFlow.from_client_secrets_file(str(cred_file), SCOPES)
            creds = flow.run_local_server(port=0, prompt="consent",
                                          success_message="Sample Vault bağlandı. Bu sekmeyi kapatabilirsin.")
        config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        config.TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        return creds

    # ------------------------------------------------------------------ Drive
    def _find(self, name: str, parent: str | None, folder: bool) -> str | None:
        q = f"name='{_esc(name)}' and trashed=false and '{parent or 'root'}' in parents"
        q += f" and mimeType{'=' if folder else '!='}'{FOLDER_MIME}'"
        res = self.drive.files().list(q=q, fields="files(id)", pageSize=1).execute()
        files = res.get("files", [])
        return files[0]["id"] if files else None

    @_locked
    def folder(self, name: str, parent: str | None = None) -> str:
        fid = self._find(name, parent, folder=True)
        if fid:
            return fid
        body = {"name": name, "mimeType": FOLDER_MIME}
        if parent:
            body["parents"] = [parent]
        return self.drive.files().create(body=body, fields="id").execute()["id"]

    @_locked
    def upload(self, path: Path, folder_id: str, mime: str = "audio/mpeg") -> str:
        """Aynı isimli dosya varsa üzerine yazar; webViewLink döner."""
        from googleapiclient.http import MediaFileUpload

        media = MediaFileUpload(str(path), mimetype=mime, resumable=True)
        existing = self._find(path.name, folder_id, folder=False)
        if existing:
            f = self.drive.files().update(fileId=existing, media_body=media, fields="webViewLink").execute()
        else:
            body = {"name": path.name, "parents": [folder_id]}
            f = self.drive.files().create(body=body, media_body=media, fields="webViewLink").execute()
        return f["webViewLink"]

    @_locked
    def song_folder(self, sample: Sample) -> str:
        """Drive: Sample_Vault / <Ana Tür> / <Ülke> / <Sanatçı - Şarkı>"""
        parent = self.folder(config.DRIVE_ROOT)
        for part in sample.song_rel.parts:
            parent = self.folder(part, parent)
        return parent

    # ----------------------------------------------------------------- Sheets
    # Sütunlar: A Kategori | B Şarkı | C Bölüm | D Süre | E Vibe | F Chop linki | G Tam şarkı | H Durum | I Proje
    #           J..M gizli yardımcılar: J şarkı, K ana tür, L ülke, M chop URL (istatistik ve kütüphane için)
    @_locked
    def ensure_sheet(self) -> tuple[str, int]:
        sid, gid = self.state.data.get("sheet_id"), self.state.data.get("sheet_gid")
        if sid is not None and gid is not None:
            return sid, gid
        body = {
            # en_US: formüllerde virgül ayracı (tr_TR'de formüller hata verir)
            "properties": {"title": config.SHEET_TITLE, "locale": "en_US"},
            "sheets": [{"properties": {
                "title": config.SHEET_TAB,
                "gridProperties": {"frozenRowCount": 1, "rowCount": LAST_ROW, "columnCount": NCOL,
                                   "rowGroupControlAfter": False},  # +/- düğmesi şarkı satırında
            }}],
        }
        res = self.sheets.spreadsheets().create(body=body).execute()
        sid = res["spreadsheetId"]
        gid = res["sheets"][0]["properties"]["sheetId"]
        self.state.data.update(sheet_id=sid, sheet_gid=gid, sheet_url=res["spreadsheetUrl"])
        self.state.save()

        self.sheets.spreadsheets().values().update(
            spreadsheetId=sid, range=f"{config.SHEET_TAB}!A1:{_col(NVIS - 1)}1",
            valueInputOption="RAW", body={"values": [config.HEADERS]},
        ).execute()
        self.sheets.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": self._layout(gid)}).execute()
        self.ensure_stats()
        return sid, gid

    @staticmethod
    def _layout(gid: int) -> list[dict]:
        def rng(r0, r1, c0, c1):
            return {"sheetId": gid, "startRowIndex": r0, "endRowIndex": r1,
                    "startColumnIndex": c0, "endColumnIndex": c1}

        def width(c, px):
            return {"updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": c, "endIndex": c + 1},
                "properties": {"pixelSize": px}, "fields": "pixelSize"}}

        status_rules = [("Yeni", "#F4F0E4"), ("Kullanıldı", "#BDB8A8"), ("Favori", "#F2B544")]
        body_fmt = {"backgroundColor": _rgb(BG), "wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE",
                    "textFormat": {"fontFamily": FONT, "fontSize": 10, "bold": False, "foregroundColor": _rgb(INK)}}
        head_fmt = {"backgroundColor": _rgb(INK), "horizontalAlignment": "LEFT", "verticalAlignment": "MIDDLE",
                    "textFormat": {"fontFamily": FONT, "fontSize": 10, "bold": True, "foregroundColor": _rgb(BG)}}
        line = {"style": "SOLID", "width": 1, "color": _rgb(LINE)}
        reqs: list[dict] = [
            {"updateSheetProperties": {"properties": {"sheetId": gid, "gridProperties": {
                "hideGridlines": True, "frozenRowCount": 1, "rowGroupControlAfter": False, "columnCount": NCOL}},
                "fields": "gridProperties(hideGridlines,frozenRowCount,rowGroupControlAfter,columnCount)"}},
            {"repeatCell": {"range": rng(1, LAST_ROW, 0, NVIS), "cell": {"userEnteredFormat": body_fmt},
                            "fields": "userEnteredFormat(backgroundColor,wrapStrategy,verticalAlignment,textFormat)"}},
            {"repeatCell": {"range": rng(0, 1, 0, NVIS), "cell": {"userEnteredFormat": head_fmt},
                            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat)"}},
            {"updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                "properties": {"pixelSize": 40}, "fields": "pixelSize"}},
            {"repeatCell": {"range": rng(1, LAST_ROW, 5, 8),
                            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                            "fields": "userEnteredFormat.horizontalAlignment"}},
            {"updateBorders": {"range": rng(1, LAST_ROW, 0, NVIS), "innerHorizontal": line, "bottom": line}},
            {"setBasicFilter": {"filter": {"range": rng(0, LAST_ROW, 0, NVIS)}}},
            {"setDataValidation": {
                "range": rng(1, LAST_ROW, 7, 8),
                "rule": {"condition": {"type": "ONE_OF_LIST",
                                       "values": [{"userEnteredValue": s} for s in config.STATUSES]},
                         "showCustomUi": True, "strict": True}}},
            # yardımcı sütunlar (J..M) gizli
            {"updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": NVIS, "endIndex": NCOL},
                "properties": {"hiddenByUser": True}, "fields": "hiddenByUser"}},
        ]
        for c, px in enumerate([230, 270, 150, 130, 300, 110, 110, 110, 200]):
            reqs.append(width(c, px))
        for text, color in status_rules:
            reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
                "ranges": [rng(1, LAST_ROW, 7, 8)],
                "booleanRule": {
                    "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": text}]},
                    "format": {"backgroundColor": _rgb(color)}}}}})
        return reqs

    @_locked
    def apply_theme(self) -> None:
        """Var olan tabloya temayı, 9. sütunu ve yardımcı sütunları uygular; satırları yeniden renklendirir."""
        sid, gid = self.ensure_sheet()
        svc = self.sheets.spreadsheets()
        tab = config.SHEET_TAB
        # önce ızgarayı genişlet (yeni sütunlara yazabilmek için)
        svc.batchUpdate(spreadsheetId=sid, body={"requests": [{"updateSheetProperties": {"properties": {
            "sheetId": gid, "gridProperties": {"columnCount": NCOL}}, "fields": "gridProperties.columnCount"}}]}).execute()
        svc.values().update(spreadsheetId=sid, range=f"{tab}!A1:{_col(NVIS - 1)}1", valueInputOption="RAW",
                            body={"values": [config.HEADERS]}).execute()
        cfs = svc.get(spreadsheetId=sid, fields="sheets(conditionalFormats)").execute()["sheets"][0].get(
            "conditionalFormats", [])
        reqs = [{"deleteConditionalFormatRule": {"sheetId": gid, "index": i}} for i in range(len(cfs) - 1, -1, -1)]
        reqs += self._layout(gid)
        self.state.data["genre_colors"] = {}
        rows = svc.values().get(spreadsheetId=sid, range=f"{tab}!A2:{_col(NCOL - 1)}{LAST_ROW}").execute().get("values", [])
        fcol = svc.values().get(spreadsheetId=sid, range=f"{tab}!F2:F{LAST_ROW}",
                                valueRenderOption="FORMULA").execute().get("values", [])
        from .models import broad_genre
        color, helper = None, []
        song = genre = country = ""
        for i, r in enumerate(rows):
            r = r + [""] * (NCOL - len(r))
            if r[1]:  # şarkı satırı
                parts = [p.strip() for p in r[0].lstrip("'").split("•")]
                song, genre, country = r[1], broad_genre(parts[0]), (parts[2] if len(parts) > 2 else "")
                color = self._genre_color(genre)
                reqs += self._fmt_row(gid, i + 1, color, True)
                helper.append((i + 2, [song, genre, country, ""]))
            elif any(r[:NVIS]) and color:  # crop satırı
                reqs += self._fmt_row(gid, i + 1, self._tint(color), False)
                formula = (fcol[i][0] if i < len(fcol) and fcol[i] else "")
                m = re.search(r'HYPERLINK\("([^"]+)"', formula)
                helper.append((i + 2, [song, genre, country, m.group(1) if m else ""]))
        svc.batchUpdate(spreadsheetId=sid, body={"requests": reqs}).execute()
        if rows:
            self._relink(sid, 2, len(rows) + 1)
        if helper:
            svc.values().batchUpdate(spreadsheetId=sid, body={"valueInputOption": "RAW", "data": [
                {"range": f"{tab}!{_col(NVIS)}{row}:{_col(NCOL - 1)}{row}", "values": [vals]} for row, vals in helper
            ]}).execute()
        self.state.save()
        self.ensure_stats()

    @staticmethod
    def _fmt_row(gid: int, r: int, bg: str, bold: bool) -> list[dict]:
        def rc(c0, c1, fmt, fields):
            return {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": r, "endRowIndex": r + 1,
                                             "startColumnIndex": c0, "endColumnIndex": c1},
                                   "cell": {"userEnteredFormat": fmt}, "fields": fields}}
        text = {"fontFamily": FONT, "fontSize": 10, "bold": bold, "foregroundColor": _rgb(INK)}
        link = {"fontFamily": FONT, "fontSize": 10, "bold": bold, "foregroundColor": _rgb(ACCENT)}
        return [rc(0, NVIS, {"backgroundColor": _rgb(bg), "textFormat": text},
                   "userEnteredFormat(backgroundColor,textFormat)"),
                rc(5, 7, {"textFormat": link}, "userEnteredFormat.textFormat")]

    def _relink(self, sid: str, first: int, last: int) -> None:
        """Hücre biçimi yazmak HYPERLINK formülünün tıklanabilirliğini siler; F:G formüllerini aynen
        yeniden yazarak linkleri geri getirir. Biçimlendirmeden SONRA çağrılmalı (satırlar 1 tabanlı)."""
        svc = self.sheets.spreadsheets().values()
        rng = f"{config.SHEET_TAB}!F{first}:G{last}"
        vals = svc.get(spreadsheetId=sid, range=rng, valueRenderOption="FORMULA").execute().get("values", [])
        if vals:
            svc.update(spreadsheetId=sid, range=rng, valueInputOption="USER_ENTERED", body={"values": vals}).execute()

    # --- Şarkı bazlı gruplu satırlar -----------------------------------------
    # Şarkı satırı: Kategori | Sanatçı - Şarkı | "N crop" | | | | 🎵 Tamamı | | | (gizli: şarkı, tür, ülke)
    # Crop satırı : (boş)    | (boş)           | Bölüm    | Süre | Vibe | ▶ Chop Çal | | Durum | Proje | (gizli: ..., chop URL)
    # Crop satırları şarkı satırının altında katlanabilir grup olarak durur.
    def _genre_color(self, genre: str) -> str:
        colors = self.state.data["genre_colors"]
        if genre not in colors:
            colors[genre] = PASTELS[len(colors) % len(PASTELS)]
        return colors[genre]

    @staticmethod
    def _tint(hex_color: str, amount: float = 0.55) -> str:
        c = _rgb(hex_color)
        return "#%02X%02X%02X" % tuple(int((v + (1 - v) * amount) * 255) for v in (c["red"], c["green"], c["blue"]))

    @_locked
    def add_crop(self, sample: Sample, chop_link: str, full_link: str) -> str:
        sid, gid = self.ensure_sheet()
        tab = config.SHEET_TAB
        last = _col(NCOL - 1)

        def text(v: str) -> str:  # formül enjeksiyonunu engelle
            return "'" + v if v[:1] in "=+-@" else v

        def fmt(r, bg, bold):
            return self._fmt_row(gid, r, bg, bold)

        def group(r0, r1):
            r = {"sheetId": gid, "dimension": "ROWS", "startIndex": r0, "endIndex": r1}
            return [{"addDimensionGroup": {"range": r}},
                    {"updateDimensionGroup": {"dimensionGroup": {"range": r, "depth": 1, "collapsed": True},
                                              "fields": "collapsed"}}]

        base = self._genre_color(sample.main_genre)
        parent_bg, child_bg = base, self._tint(base)
        song, genre, country = sample.song_label, sample.main_genre, sample.country
        child = ["", "", text(sample.section), sample.duration_text, text(sample.vibe_text),
                 f'=HYPERLINK("{chop_link}","▶ Chop Çal")', "", "Yeni", "", song, genre, country, chop_link]
        parent = [text(sample.category), text(song), "1 crop", "", text(sample.source_note), "",
                  f'=HYPERLINK("{full_link}","🎵 Tamamı")', "", "", song, genre, country, ""]

        svc = self.sheets.spreadsheets()
        rows = svc.values().get(spreadsheetId=sid, range=f"{tab}!A2:{last}{LAST_ROW}").execute().get("values", [])
        p = next((i for i, r in enumerate(rows) if len(r) > 1 and r[1] == sample.song_label), None)

        if p is None:  # yeni şarkı: sona ekle
            top = 1 + len(rows)  # ilk boş satırın 0-tabanlı indeksi
            svc.values().update(spreadsheetId=sid, range=f"{tab}!A{top + 1}:{last}{top + 2}",
                                valueInputOption="USER_ENTERED", body={"values": [parent, child]}).execute()
            reqs = fmt(top, parent_bg, True) + fmt(top + 1, child_bg, False) + group(top + 1, top + 2)
            touched = (top + 1, top + 2)
        else:  # mevcut şarkıya crop ekle
            n = 0
            while p + 1 + n < len(rows) and not (len(rows[p + 1 + n]) > 1 and rows[p + 1 + n][1]) \
                    and any(rows[p + 1 + n]):
                n += 1
            parent_idx = p + 1  # sayfadaki 0-tabanlı satır
            new_idx = parent_idx + n + 1
            pre: list[dict] = []
            if n:  # eski grubu kaldır, satır ekledikten sonra yeniden kurulacak
                pre.append({"deleteDimensionGroup": {"range": {
                    "sheetId": gid, "dimension": "ROWS", "startIndex": parent_idx + 1, "endIndex": new_idx}}})
            pre.append({"insertDimension": {"range": {
                "sheetId": gid, "dimension": "ROWS", "startIndex": new_idx, "endIndex": new_idx + 1},
                "inheritFromBefore": True}})
            svc.batchUpdate(spreadsheetId=sid, body={"requests": pre}).execute()
            svc.values().update(spreadsheetId=sid, range=f"{tab}!A{new_idx + 1}:{last}{new_idx + 1}",
                                valueInputOption="USER_ENTERED", body={"values": [child]}).execute()
            svc.values().update(spreadsheetId=sid, range=f"{tab}!C{parent_idx + 1}",
                                valueInputOption="RAW", body={"values": [[f"{n + 1} crop"]]}).execute()
            reqs = fmt(new_idx, child_bg, False) + group(parent_idx + 1, new_idx + 1)
            touched = (new_idx + 1, new_idx + 1)

        svc.batchUpdate(spreadsheetId=sid, body={"requests": reqs}).execute()
        self._relink(sid, *touched)
        self.state.save()
        return self.state.data["sheet_url"]

    # ------------------------------------------------------------ Kütüphane
    @_locked
    def read_library(self) -> list[dict]:
        """Tablodaki tüm crop'lar (uygulama içi kütüphane için)."""
        sid, _ = self.ensure_sheet()
        rows = self.sheets.spreadsheets().values().get(
            spreadsheetId=sid, range=f"{config.SHEET_TAB}!A2:{_col(NCOL - 1)}{LAST_ROW}").execute().get("values", [])
        out, cat, song = [], "", ""
        for i, r in enumerate(rows):
            r = r + [""] * (NCOL - len(r))
            if r[1]:
                cat, song = r[0], r[1]
                continue
            if not (r[2] or r[3]):
                continue
            out.append(dict(row=i + 2, category=cat, song=r[9] or song, section=r[2], duration=r[3], vibe=r[4],
                            status=r[7], project=r[8], genre=r[10], country=r[11], url=r[12]))
        return out

    @_locked
    def update_crop(self, song: str, section: str, duration: str,
                    status: str | None = None, project: str | None = None) -> bool:
        """Crop satırını (şarkı+bölüm+süre ile) bulup Durum/Proje hücrelerini günceller."""
        sid, _ = self.ensure_sheet()
        tab = config.SHEET_TAB
        svc = self.sheets.spreadsheets().values()
        rows = svc.get(spreadsheetId=sid, range=f"{tab}!A2:{_col(NCOL - 1)}{LAST_ROW}").execute().get("values", [])
        cur = ""
        for i, r in enumerate(rows):
            r = r + [""] * (NCOL - len(r))
            if r[1]:
                cur = r[1]
                continue
            if (r[9] or cur) == song and r[2] == section and r[3] == duration:
                data = []
                if status is not None:
                    data.append({"range": f"{tab}!H{i + 2}", "values": [[status]]})
                if project is not None:
                    data.append({"range": f"{tab}!I{i + 2}", "values": [[project]]})
                if data:
                    svc.batchUpdate(spreadsheetId=sid, body={"valueInputOption": "RAW", "data": data}).execute()
                return True
        return False

    # ----------------------------------------------------------- İstatistik
    @_locked
    def ensure_stats(self) -> int:
        """'İstatistik' sekmesini (canlı formüllerle) oluşturur/günceller."""
        sid, _ = self.ensure_sheet()
        svc = self.sheets.spreadsheets()
        meta = svc.get(spreadsheetId=sid, fields="sheets(properties(sheetId,title))").execute()
        gid = next((s["properties"]["sheetId"] for s in meta["sheets"]
                    if s["properties"]["title"] == config.STATS_TAB), None)
        if gid is None:
            res = svc.batchUpdate(spreadsheetId=sid, body={"requests": [{"addSheet": {"properties": {
                "title": config.STATS_TAB, "index": 1,
                "gridProperties": {"rowCount": 60, "columnCount": 9, "hideGridlines": True}}}}]}).execute()
            gid = res["replies"][0]["addSheet"]["properties"]["sheetId"]
        S = config.SHEET_TAB
        H = f"{S}!H2:H"
        idx = f'MOD(TODAY(),COUNTIF({H},"Yeni"))+1'
        pick = lambda col: f'=IFERROR(INDEX(FILTER({S}!{col}2:{col},{H}="Yeni"),{idx}),"—")'
        q = lambda text: f'=IFERROR(QUERY({S}!A2:M,"{text}",0),"—")'
        cells = {
            "A1": "SAMPLE VAULT · İSTATİSTİK  統計",
            "A3": "ÖZET  概要", "D3": "ANA TÜR · şarkı  分類", "G3": "ÜLKE · şarkı  国",
            "A4": "Şarkı", "B4": f"=COUNTA({S}!B2:B)",
            "A5": "Crop", "B5": f"=COUNTA({H})",
            "A6": "Yeni", "B6": f'=COUNTIF({H},"Yeni")',
            "A7": "Kullanıldı", "B7": f'=COUNTIF({H},"Kullanıldı")',
            "A8": "Favori", "B8": f'=COUNTIF({H},"Favori")',
            "A9": "Kullanım oranı", "B9": "=IFERROR(B7/B5,0)",
            "D4": q("select K, count(B) where B is not null and K is not null group by K order by count(B) desc "
                    "label K 'Tür', count(B) 'Şarkı'"),
            "G4": q("select L, count(B) where B is not null and L is not null group by L order by count(B) desc "
                    "label L 'Ülke', count(B) 'Şarkı'"),
            "A12": "BUGÜNÜN SAMPLE'I  今日",
            "A13": "Şarkı", "B13": pick("J"), "A14": "Bölüm", "B14": pick("C"), "A15": "Süre", "B15": pick("D"),
            "A16": "Dinle", "B16": f'=IFERROR(HYPERLINK(INDEX(FILTER({S}!M2:M,{H}="Yeni"),{idx}),"▶ Çal"),"—")',
            "A19": "EN ÇOK CROP  多", "D19": "EN ÇOK KULLANILAN  使用", "G19": "FAVORİLER  愛",
            "A20": q("select J, count(H) where H is not null group by J order by count(H) desc limit 5 "
                     "label J 'Şarkı', count(H) 'Crop'"),
            "D20": q("select J, count(H) where H = 'Kullanıldı' group by J order by count(H) desc limit 5 "
                     "label J 'Şarkı', count(H) 'Kullanıldı'"),
            "G20": q("select J, C, D where H = 'Favori' limit 10 label J 'Şarkı', C 'Bölüm', D 'Süre'"),
            "A29": "PROJELER  案件",
            "A30": q("select I, count(H) where I is not null group by I order by count(H) desc limit 10 "
                     "label I 'Proje', count(H) 'Sample'"),
        }
        svc.values().batchUpdate(spreadsheetId=sid, body={"valueInputOption": "USER_ENTERED", "data": [
            {"range": f"{config.STATS_TAB}!{a1}", "values": [[v]]} for a1, v in cells.items()]}).execute()

        def rng(r0, r1, c0, c1):
            return {"sheetId": gid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}

        base = {"backgroundColor": _rgb(BG), "verticalAlignment": "MIDDLE",
                "textFormat": {"fontFamily": FONT, "fontSize": 10, "foregroundColor": _rgb(INK)}}
        sec = {"backgroundColor": _rgb(INK), "textFormat": {"fontFamily": FONT, "fontSize": 10, "bold": True,
                                                              "foregroundColor": _rgb(BG)}}
        reqs = [
            {"repeatCell": {"range": rng(0, 60, 0, 9), "cell": {"userEnteredFormat": base},
                            "fields": "userEnteredFormat(backgroundColor,verticalAlignment,textFormat)"}},
            {"repeatCell": {"range": rng(0, 1, 0, 9), "cell": {"userEnteredFormat": {"textFormat": {
                "fontFamily": FONT, "fontSize": 14, "bold": True, "foregroundColor": _rgb(INK)}}},
                "fields": "userEnteredFormat.textFormat"}},
            {"updateDimensionProperties": {"range": {"sheetId": gid, "dimension": "ROWS", "startIndex": 0,
                                                     "endIndex": 1}, "properties": {"pixelSize": 44}, "fields": "pixelSize"}},
            {"repeatCell": {"range": rng(8, 9, 1, 2), "cell": {"userEnteredFormat": {
                "numberFormat": {"type": "PERCENT", "pattern": "0%"}}}, "fields": "userEnteredFormat.numberFormat"}},
            {"repeatCell": {"range": rng(3, 9, 1, 2), "cell": {"userEnteredFormat": {"horizontalAlignment": "RIGHT"}},
                            "fields": "userEnteredFormat.horizontalAlignment"}},
            {"repeatCell": {"range": rng(15, 16, 1, 2), "cell": {"userEnteredFormat": {"textFormat": {
                "fontFamily": FONT, "fontSize": 10, "foregroundColor": _rgb(ACCENT)}}},
                "fields": "userEnteredFormat.textFormat"}},
        ]
        for r, c0, c1 in ((2, 0, 2), (2, 3, 5), (2, 6, 8), (11, 0, 2), (18, 0, 2), (18, 3, 5), (18, 6, 9), (28, 0, 3)):
            reqs.append({"repeatCell": {"range": rng(r, r + 1, c0, c1), "cell": {"userEnteredFormat": sec},
                                        "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
        for c, px in enumerate([220, 130, 24, 220, 130, 24, 220, 130, 110]):
            reqs.append({"updateDimensionProperties": {"range": {"sheetId": gid, "dimension": "COLUMNS",
                         "startIndex": c, "endIndex": c + 1}, "properties": {"pixelSize": px}, "fields": "pixelSize"}})
        svc.batchUpdate(spreadsheetId=sid, body={"requests": reqs}).execute()
        self.state.data["stats_gid"] = gid
        self.state.save()
        return gid
