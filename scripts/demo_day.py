"""Fill a new database with an example company. Needs no model.

    python scripts/demo_day.py        then sign in as maya@tinlantern.example / lantern-demo
    python scripts/demo_day.py de     the same in German
"""

import os
import sys

from tresen import demo
from tresen.app import create_company, create_user
from tresen.db import Database

db = Database(os.environ.get("TRESEN_DB", "sqlite:///tresen.db"))
shop = demo.GERMAN if "de" in sys.argv[1:] else demo.AMERICAN
company_id = create_company(db, owner_id=create_user(db, shop.person, "maya@tinlantern.example", "lantern-demo"), **shop.company, mode="live")
demo.fill(db, company_id, shop)
demo.fill_examples(db, company_id, shop)
