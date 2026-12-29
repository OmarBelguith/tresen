"""Fill a new database with the example workshop. Needs no model.

    python scripts/demo_day.py        then sign in as mara@radwerk.example / radwerk-demo
    python scripts/demo_day.py de     the same in German
"""

import os
import sys

from tresen import demo
from tresen.app import create_company, create_user
from tresen.db import Database

db = Database(os.environ.get("TRESEN_DB", "sqlite:///tresen.db"))
shop = demo.GERMAN if "de" in sys.argv[1:] else demo.ENGLISH
company_id = create_company(db, owner_id=create_user(db, "Mara", "mara@radwerk.example", "radwerk-demo"), **shop.company, mode="live")
demo.fill(db, company_id, shop)
demo.fill_examples(db, company_id, shop)
