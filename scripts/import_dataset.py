"""Import supplied JSON/CSV files. Usage: python scripts/import_dataset.py path/to/extracted-dataset"""
import sys,json,csv,pathlib
from sqlmodel import Session
from app.db import init_db,engine
from app.models import Restaurant,Dish
def norm(x): return str(x or "").strip()
def main(folder):
    folder=pathlib.Path(folder); init_db()
    with Session(engine) as s:
        for p in folder.rglob("*.json"):
            try: data=json.loads(p.read_text(encoding="utf-8"))
            except: continue
            if isinstance(data,dict):
                for k,v in data.items():
                    if isinstance(v,list) and ("restaurant" in k.lower() or "dish" in k.lower()): data=v; break
            if isinstance(data,list) and data and isinstance(data[0],dict):
                if any("restaurant" in str(k).lower() for k in data[0]):
                    for i,x in enumerate(data):
                        rid=norm(x.get("id") or x.get("restaurant_id") or f"rest-{i}")
                        if not s.get(Restaurant,rid):
                            s.add(Restaurant(id=rid,name=norm(x.get("name") or x.get("restaurant_name") or rid),cuisine=norm(x.get("cuisine") or "Indian"),city=norm(x.get("city") or "Hyderabad"),rating=float(x.get("rating") or 4),description=norm(x.get("description"))))
        for p in folder.rglob("*.csv"):
            try:
                with p.open(encoding="utf-8-sig",newline="") as f:
                    for i,x in enumerate(csv.DictReader(f)):
                        low={k.lower().strip():v for k,v in x.items()}
                        if "dish" not in p.name.lower() and not any(k in low for k in ("dish_name","dish","food_name")): continue
                        did=norm(low.get("id") or low.get("dish_id") or f"{p.stem}-{i}")
                        if s.get(Dish,did): continue
                        rid=norm(low.get("restaurant_id") or low.get("restaurantid"))
                        if not rid: continue
                        try: price=float(low.get("price") or 0)
                        except: price=0
                        allergens=low.get("allergens") or "[]"
                        if not allergens.startswith("["): allergens=json.dumps([a.strip().lower() for a in allergens.split(",") if a.strip()])
                        s.add(Dish(id=did,restaurant_id=rid,name=norm(low.get("name") or low.get("dish_name") or low.get("dish")),price=price,diet=norm(low.get("diet") or ("veg" if str(low.get("veg","")).lower() in ("yes","true","1") else "nonveg")),spice_level=int(float(low.get("spice_level") or 2)),allergens=allergens,jain_friendly=str(low.get("jain_friendly","")).lower() in ("true","yes","1"),prep_time=int(float(low.get("prep_time") or 15))))
            except Exception as e: print("Skipped",p,e)
        s.commit()
    print("Import complete. Inspect counts and field mappings before evaluation.")
if __name__=="__main__": main(sys.argv[1])
