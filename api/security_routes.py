"""Security panel endpoints. Only the local GUI may use them."""

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from security import findings, targets
from security.scans import current_network, find_nmap, manager
from security.targets import TargetError

LOCAL_HOSTS = ("127.0.0.1", "localhost")


def local_gui_only(host: str = Header(""), x_april_client: str = Header("")):
    """Other websites can't send this header, and the host check stops disguised ones."""
    if host.split(":")[0].lower() not in LOCAL_HOSTS or x_april_client != "gui":
        raise HTTPException(status_code=403, detail="Only the local JARVIS app can do this.")


router = APIRouter(prefix="/security", dependencies=[Depends(local_gui_only)])


class TargetRequest(BaseModel):
    name: str
    kind: str
    address: str
    permission: bool = False
    reference: str = ""
    starts: str = ""
    ends: str = ""


class NetworkRequest(BaseModel):
    name: str
    permission: bool = False


class ScanRequest(BaseModel):
    confirmed: bool = False


def _allowed(action, *arguments):
    try:
        return action(*arguments)
    except TargetError as error:
        targets.log("refused", detail=str(error))
        raise HTTPException(status_code=400, detail=str(error)) from None


@router.get("")
def overview():
    return {
        "targets": _allowed(targets.list_targets),
        "scan": manager.state(),
        "nmap": find_nmap() is not None,
    }


@router.post("/targets")
def add_target(request: TargetRequest):
    return _allowed(lambda: targets.add_target(**request.model_dump()))


@router.delete("/targets/{number}")
def remove_target(number: int):
    _allowed(targets.remove_target, number)
    return {"success": True}


@router.post("/networks")
def add_network(request: NetworkRequest):
    return _allowed(
        lambda: targets.add_network(request.name, request.permission, current_network())
    )


@router.post("/scans/{number}")
def start_scan(number: int, request: ScanRequest):
    _allowed(manager.start, number, request.confirmed)
    return manager.state()


@router.delete("/scans")
def stop_scan():
    manager.stop()
    return manager.state()


@router.get("/results/{number}")
def get_result(number: int):
    result = findings.load_result(number)
    if result is None:
        raise HTTPException(status_code=404, detail="There are no results for this target yet.")
    return result


@router.post("/reports/{number}")
def make_report(number: int):
    path = findings.write_report(get_result(number))
    targets.log("report saved", number)
    return {"path": str(path)}
