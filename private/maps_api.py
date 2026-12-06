"""The web addresses for My Maps: your maps, the offline map file, road routes and country downloads."""
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import maps

api = APIRouter(prefix="/api/maps")


class OneMap(BaseModel):
    id: str = Field("", max_length=40)
    name: str = Field("", max_length=200)


class Id(BaseModel):
    id: str = Field(max_length=40)


class Item(BaseModel):
    map: str = Field(max_length=40)
    item: dict[str, Any]


class ItemId(BaseModel):
    map: str = Field(max_length=40)
    id: str = Field(max_length=40)


class Group(BaseModel):
    map: str = Field(max_length=40)
    id: str = Field("", max_length=40)
    name: str = Field("", max_length=200)


class Shown(BaseModel):
    map: str = Field(max_length=40)
    id: str = Field("", max_length=40)
    shown: bool


class Step(BaseModel):
    map: str = Field(max_length=40)
    id: str = Field(max_length=40)
    step: int = Field(ge=-1, le=1)


class Route(BaseModel):
    stops: list[dict[str, Any]] = Field(max_length=maps.MOST_STOPS)
    mode: str = Field("auto", max_length=20)


class View(BaseModel):
    lon: float
    lat: float
    zoom: float


class Want(BaseModel):
    regions: list[str] = Field(max_length=40)


@api.get("")
def all_maps():
    d = maps.data()
    return {**d, **maps.status(), "icons": maps.ICONS, "colors": maps.COLORS, "modes": maps.MODES}


@api.get("/status")
def status():
    return maps.status()


@api.post("/map")
def save_map(b: OneMap):
    return maps.save_map(b.model_dump())


@api.post("/map/remove")
def remove_map(b: Id):
    maps.remove_map(b.id)
    return {"ok": True}


@api.post("/item")
def save_item(b: Item):
    return maps.save_item(b.map, b.item)


@api.post("/item/remove")
def remove_item(b: ItemId):
    maps.remove_item(b.map, b.id)
    return {"ok": True}


@api.post("/group")
def save_group(b: Group):
    return maps.save_group(b.map, {"id": b.id, "name": b.name})


@api.post("/group/remove")
def remove_group(b: ItemId):
    maps.remove_group(b.map, b.id)
    return {"ok": True}


@api.post("/group/show")
def show_group(b: Shown):
    maps.show_group(b.map, b.id, b.shown)
    return {"ok": True}


@api.post("/group/move")
def move_group(b: Step):
    maps.move_group(b.map, b.id, b.step)
    return {"ok": True}


@api.post("/route")
def route(b: Route):
    pts = [dict(zip(("lon", "lat"), maps._point(s, "A stop"))) for s in b.stops]
    if len(pts) < 2:
        return {"line": [], "km": 0, "minutes": None, "steps": []}
    return maps.route(pts, b.mode if b.mode in maps.MODES else "auto")


@api.post("/view")
def view(b: View):
    maps.save_view(b.model_dump())
    return {"ok": True}


@api.get("/search")
def search(q: str = Query(max_length=200), lon: float | None = None, lat: float | None = None):
    """Addresses, streets, towns and named places, from the countries on this computer."""
    near = (lon, lat) if lon is not None and lat is not None else None
    return {"results": maps.find(q[:200], near) if not maps.searching() else [], "why": maps.searching()}


@api.get("/regions")
def regions():
    return maps.catalog()


@api.post("/regions")
def change(b: Want):
    maps.change(b.regions)
    return maps.status()


@api.get("/tiles")
def tiles():
    """The offline map. The map viewer reads it in parts (Range requests)."""
    f = maps.map_file()
    if not f:
        raise HTTPException(404, "No map yet")
    return FileResponse(f, media_type="application/octet-stream")
