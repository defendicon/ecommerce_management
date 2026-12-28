import json
import re
from http.client import HTTPSConnection


def lookup(cn, token, path):
    if not token or not re.fullmatch(r"/[a-zA-Z0-9_/-]+/\{cn\}", path or ""):
        raise ValueError("Configure the merchant tracking path and token")
    if not re.fullmatch(r"[0-9A-Za-z-]{5,50}", cn or ""):
        raise ValueError("Invalid tracking number")
    connection = HTTPSConnection("api.postex.pk", timeout=10)
    try:
        connection.request("GET", path.format(cn=cn), headers={"token": token})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Tracking unavailable")
        payload = json.loads(response.read(262144))
        row = payload.get("dist")
        if (str(payload.get("statusCode")) != "200" or not isinstance(row, dict)
                or str(row.get("trackingNumber")) != cn):
            raise ValueError("Unverified tracking response")
        status = row.get("transactionStatus")
        if not isinstance(status, str) or not status.strip():
            raise ValueError("Missing status")
        return status.strip()
    finally:
        connection.close()
