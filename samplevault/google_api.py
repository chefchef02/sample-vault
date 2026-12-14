"""Google Drive yükleme + Google Sheets arayüzü (OAuth)."""
from __future__ import annotations

import json
from pathlib import Path

from . import config
from .models import Sample

# Yalnızca uygulamanın kendi oluşturduğu dosyalara erişim (Drive + Sheets API için yeterli, "hassas" kapsam yok)
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"
LAST_ROW = 2000  # biçimlendirme/doğrulama bu satıra kadar uygulanır

# Tema: Teenage Engineering tarzı krem zemin + mono font + turuncu vurgu, küçük Japon dokunuşları
BG = "#E9E4D6"
INK = "#1C1C1A"
LINE = "#C9C2AE"
ACCENT = "#E0480F"
FONT = "Space Mono"
# Ana tür başına döngüyle atanan sönük (muted) tonlar
PASTELS = ["#D3DCC8", "#E6D3B3", "#CFDCE3", "#E8CDC2", "#DAD3E6", "#EADFA6",
           "#C6DDD5", "#E5C8B0", "#D8D5C6", "#D7E2BD", "#E2C6D3", "#C9D3E8"]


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

    def folder(self, name: str, parent: str | None = None) -> str:
        fid = self._find(name, parent, folder=True)
        if fid:
            return fid
        body = {"name": name, "mimeType": FOLDER_MIME}
        if parent:
            body["parents"] = [parent]
        return self.drive.files().create(body=body, fields="id").execute()["id"]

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

    def song_folder(self, sample: Sample) -> str:
        """Drive: Sample_Vault / <Ana Tür> / <Ülke> / <Sanatçı - Şarkı>"""
        parent = self.folder(config.DRIVE_ROOT)
        for part in sample.song_rel.parts:
            parent = self.folder(part, parent)
        return parent

    # ----------------------------------------------------------------- Sheets
    def ensure_sheet(self) -> tuple[str, int]:
        sid, gid = self.state.data.get("sheet_id"), self.state.data.get("sheet_gid")
        if sid is not None and gid is not None:
            return sid, gid
        body = {
            # en_US: formüllerde virgül ayracı (tr_TR'de formüller hata verir)
            "properties": {"title": config.SHEET_TITLE, "locale": "en_US"},
            "sheets": [{"properties": {
                "title": config.SHEET_TAB,
                "gridProperties": {"frozenRowCount": 1, "rowCount": LAST_ROW, "columnCount": 8,
                                   "rowGroupControlAfter": False},  # +/- düğmesi şarkı satırında
            }}],
        }
        res = self.sheets.spreadsheets().create(body=body).execute()
        sid = res["spreadsheetId"]
        gid = res["sheets"][0]["properties"]["sheetId"]
        self.state.data.update(sheet_id=sid, sheet_gid=gid, sheet_url=res["spreadsheetUrl"])
        self.state.save()

        self.sheets.spreadsheets().values().update(
            spreadsheetId=sid, range=f"{config.SHEET_TAB}!A1:H1",
            valueInputOption="RAW", body={"values": [config.HEADERS]},
        ).execute()
        self.sheets.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": self._layout(gid)}).execute()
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
                "hideGridlines": True, "frozenRowCount": 1, "rowGroupControlAfter": False}},
                "fields": "gridProperties(hideGridlines,frozenRowCount,rowGroupControlAfter)"}},
            {"repeatCell": {"range": rng(1, LAST_ROW, 0, 8), "cell": {"userEnteredFormat": body_fmt},
                            "fields": "userEnteredFormat(backgroundColor,wrapStrategy,verticalAlignment,textFormat)"}},
            {"repeatCell": {"range": rng(0, 1, 0, 8), "cell": {"userEnteredFormat": head_fmt},
                            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat)"}},
            {"updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                "properties": {"pixelSize": 40}, "fields": "pixelSize"}},
            {"repeatCell": {"range": rng(1, LAST_ROW, 5, 8),
                            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                            "fields": "userEnteredFormat.horizontalAlignment"}},
            {"updateBorders": {"range": rng(1, LAST_ROW, 0, 8), "innerHorizontal": line, "bottom": line}},
            {"setBasicFilter": {"filter": {"range": rng(0, LAST_ROW, 0, 8)}}},
            {"setDataValidation": {
                "range": rng(1, LAST_ROW, 7, 8),
                "rule": {"condition": {"type": "ONE_OF_LIST",
                                       "values": [{"userEnteredValue": s} for s in config.STATUSES]},
                         "showCustomUi": True, "strict": True}}},
        ]
        for c, px in enumerate([230, 270, 150, 130, 300, 110, 110, 110]):
            reqs.append(width(c, px))
        for text, color in status_rules:
            reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
                "ranges": [rng(1, LAST_ROW, 7, 8)],
                "booleanRule": {
                    "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": text}]},
                    "format": {"backgroundColor": _rgb(color)}}}}})
        return reqs

    def apply_theme(self) -> None:
        """Var olan tabloya temayı uygular ve satırları ana türe göre yeniden renklendirir."""
        sid, gid = self.ensure_sheet()
        svc = self.sheets.spreadsheets()
        svc.values().update(spreadsheetId=sid, range=f"{config.SHEET_TAB}!A1:H1", valueInputOption="RAW",
                            body={"values": [config.HEADERS]}).execute()
        cfs = svc.get(spreadsheetId=sid, fields="sheets(conditionalFormats)").execute()["sheets"][0].get(
            "conditionalFormats", [])
        reqs = [{"deleteConditionalFormatRule": {"sheetId": gid, "index": i}} for i in range(len(cfs) - 1, -1, -1)]
        reqs += self._layout(gid)
        self.state.data["genre_colors"] = {}
        rows = svc.values().get(spreadsheetId=sid, range=f"{config.SHEET_TAB}!A2:H{LAST_ROW}").execute().get("values", [])
        from .models import broad_genre
        color = None
        for i, r in enumerate(rows):
            if len(r) > 1 and r[1]:  # şarkı satırı
                color = self._genre_color(broad_genre(r[0].split("•")[0].strip()))
                reqs += self._fmt_row(gid, i + 1, color, True)
            elif any(r) and color:  # crop satırı
                reqs += self._fmt_row(gid, i + 1, self._tint(color), False)
        svc.batchUpdate(spreadsheetId=sid, body={"requests": reqs}).execute()
        self.state.save()

    @staticmethod
    def _fmt_row(gid: int, r: int, bg: str, bold: bool) -> list[dict]:
        def rc(c0, c1, fmt, fields):
            return {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": r, "endRowIndex": r + 1,
                                             "startColumnIndex": c0, "endColumnIndex": c1},
                                   "cell": {"userEnteredFormat": fmt}, "fields": fields}}
        text = {"fontFamily": FONT, "fontSize": 10, "bold": bold, "foregroundColor": _rgb(INK)}
        link = {"fontFamily": FONT, "fontSize": 10, "bold": bold, "foregroundColor": _rgb(ACCENT)}
        return [rc(0, 8, {"backgroundColor": _rgb(bg), "textFormat": text},
                   "userEnteredFormat(backgroundColor,textFormat)"),
                rc(5, 7, {"textFormat": link}, "userEnteredFormat.textFormat")]

    # --- Şarkı bazlı gruplu satırlar -----------------------------------------
    # Şarkı satırı: Kategori | Sanatçı - Şarkı | "N crop" | | | | 🎵 Tamamı | (boş)
    # Crop satırı : (boş)    | (boş)           | Bölüm    | Süre | Vibe | ▶ Chop Çal | | Durum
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

    def add_crop(self, sample: Sample, chop_link: str, full_link: str) -> str:
        sid, gid = self.ensure_sheet()
        tab = config.SHEET_TAB

        def text(v: str) -> str:  # formül enjeksiyonunu engelle
            return "'" + v if v[:1] in "=+-@" else v

        def rng(r0, r1):
            return {"sheetId": gid, "startRowIndex": r0, "endRowIndex": r1,
                    "startColumnIndex": 0, "endColumnIndex": 8}

        def fmt(r, bg, bold):
            return self._fmt_row(gid, r, bg, bold)

        def group(r0, r1):
            r = {"sheetId": gid, "dimension": "ROWS", "startIndex": r0, "endIndex": r1}
            return [{"addDimensionGroup": {"range": r}},
                    {"updateDimensionGroup": {"dimensionGroup": {"range": r, "depth": 1, "collapsed": True},
                                              "fields": "collapsed"}}]

        base = self._genre_color(sample.main_genre)
        parent_bg, child_bg = base, self._tint(base)
        child = ["", "", text(sample.section), sample.duration_text, text(sample.vibe),
                 f'=HYPERLINK("{chop_link}","▶ Chop Çal")', "", "Yeni"]
        parent = [text(sample.category), text(sample.song_label), "1 crop", "", "", "",
                  f'=HYPERLINK("{full_link}","🎵 Tamamı")', ""]

        svc = self.sheets.spreadsheets()
        rows = svc.values().get(spreadsheetId=sid, range=f"{tab}!A2:H{LAST_ROW}").execute().get("values", [])
        p = next((i for i, r in enumerate(rows) if len(r) > 1 and r[1] == sample.song_label), None)

        if p is None:  # yeni şarkı: sona ekle
            top = 1 + len(rows)  # ilk boş satırın 0-tabanlı indeksi
            svc.values().update(spreadsheetId=sid, range=f"{tab}!A{top + 1}:H{top + 2}",
                                valueInputOption="USER_ENTERED", body={"values": [parent, child]}).execute()
            reqs = fmt(top, parent_bg, True) + fmt(top + 1, child_bg, False) + group(top + 1, top + 2)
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
            svc.values().update(spreadsheetId=sid, range=f"{tab}!A{new_idx + 1}:H{new_idx + 1}",
                                valueInputOption="USER_ENTERED", body={"values": [child]}).execute()
            svc.values().update(spreadsheetId=sid, range=f"{tab}!C{parent_idx + 1}",
                                valueInputOption="RAW", body={"values": [[f"{n + 1} crop"]]}).execute()
            reqs = fmt(new_idx, child_bg, False) + group(parent_idx + 1, new_idx + 1)

        svc.batchUpdate(spreadsheetId=sid, body={"requests": reqs}).execute()
        self.state.save()
        return self.state.data["sheet_url"]
