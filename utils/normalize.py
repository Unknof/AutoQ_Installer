from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional
import pandas as pd

def as_str(val: Optional[object]) -> Optional[str]:
    if val is None:
        return None
    t = str(val).strip()
    return t if t != "" and t.lower() != "nan" else None

def normalize_so_item(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ''
    return str(val).strip()

def parse_amount(val) -> Optional[float]:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip()
    if s == '' or s.lower() == 'nan':
        return None
    if isinstance(val, (int, float)):
        try:
            d = Decimal(str(val)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            return float(d)
        except InvalidOperation:
            return None
    if s.count(',') > 0 and s.count('.') == 0:
        s = s.replace('.', '')
        s = s.replace(',', '.')
    else:
        s = s.replace(',', '')
    try:
        d = Decimal(s).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return float(d)
    except InvalidOperation:
        return None

def parse_int(val) -> Optional[int]:
    a = parse_amount(val)
    return int(a) if a is not None else None

def normalize_item(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    if s.endswith('.0'):
        try:
            as_float = float(s)
            if as_float.is_integer():
                return str(int(as_float))
        except Exception:
            pass
    return s if s != '' and s.lower() != 'nan' else None

def normalize_date(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    if s == '' or s.lower() == 'nan':
        return None
    import re as _re
    m = _re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?$", s)
    if m:
        try:
            y = int(m.group(1)); mth = int(m.group(2)); d = int(m.group(3))
            if 1 <= mth <= 12 and 1 <= d <= 31:
                return f"{d}/{mth}/{y}"
        except Exception:
            pass
    m2 = _re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})(?:[ T].*)?$", s)
    if m2:
        try:
            d = int(m2.group(1)); mth = int(m2.group(2)); y = int(m2.group(3))
            if 1 <= mth <= 12 and 1 <= d <= 31:
                return f"{d}/{mth}/{y}"
        except Exception:
            pass
    if len(s) == 8 and s.isdigit():
        y = int(s[0:4]); m = int(s[4:6]); d = int(s[6:8])
        return f"{d}/{m}/{y}"
    return s

def parse_pob_start(val: Optional[str]) -> Optional[str]:
    s = as_str(val)
    if not s:
        return None
    parts = s.split('/')
    if len(parts) == 3 and all(p.strip().isdigit() for p in parts):
        try:
            m = int(parts[0]); d = int(parts[1]); y = int(parts[2])
            if y < 100:
                y += 2000
            if 1 <= m <= 12 and 1 <= d <= 31:
                return f"{d}/{m}/{y}"
        except Exception:
            pass
    return s