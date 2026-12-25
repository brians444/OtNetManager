import ipaddress
import subprocess
import platform
import re
from typing import List, Dict, Set, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from sqlalchemy.orm import Session

from ..models.user import DeviceInterface


def get_all_ips_in_subnet(cidr: str) -> List[str]:
  """Get all usable host IPs in a subnet (excludes network and broadcast)"""
  try:
    network = ipaddress.ip_network(cidr, strict=False)
    return [str(ip) for ip in network.hosts()]
  except ValueError:
    return []


def get_used_ips_in_subnet(db: Session, subnet_id: int) -> Set[str]:
  """Get set of IPs currently assigned to device interfaces in a subnet"""
  interfaces = db.query(DeviceInterface.ip_address).filter(
    DeviceInterface.subnet_id == subnet_id,
    DeviceInterface.ip_address.isnot(None)
  ).all()
  return {i.ip_address for i in interfaces if i.ip_address}


def get_used_ips_by_subnet(
  db: Session, subnet_ids: Optional[List[int]] = None
) -> Dict[int, Dict[str, Set]]:
  """Una sola query: por subred, las IPs asignadas y los dispositivos que las
  usan. Devuelve {subnet_id: {"ips": set[str], "devices": set[int]}}."""
  query = db.query(
    DeviceInterface.subnet_id, DeviceInterface.ip_address, DeviceInterface.device_id
  ).filter(
    DeviceInterface.subnet_id.isnot(None),
    DeviceInterface.ip_address.isnot(None),
  )
  if subnet_ids is not None:
    query = query.filter(DeviceInterface.subnet_id.in_(subnet_ids))
  usage: Dict[int, Dict[str, Set]] = {}
  for subnet_id, ip, device_id in query.all():
    if not ip:
      continue
    entry = usage.setdefault(subnet_id, {"ips": set(), "devices": set()})
    entry["ips"].add(ip)
    entry["devices"].add(device_id)
  return usage


def compute_subnet_capacity(
  cidr: str, gateway: Optional[str], used_ips: Set[str]
) -> Dict[str, int]:
  """Capacidad real de una subred sin enumerar todas sus IPs.

  Reservadas: direccion de red, broadcast y gateway (si cae dentro del rango
  de hosts). usable_ips = hosts asignables a dispositivos; free_ips = las que
  quedan libres. Una IP usada que coincide con el gateway (p.ej. el router
  cargado como dispositivo) no se descuenta dos veces."""
  try:
    network = ipaddress.ip_network(cidr, strict=False)
  except ValueError:
    return {"total_hosts": 0, "usable_ips": 0, "used_ips": 0, "free_ips": 0}

  if network.prefixlen >= network.max_prefixlen - 1:
    total_hosts = network.num_addresses  # /31 y /32 no reservan red/broadcast
  else:
    total_hosts = network.num_addresses - 2

  def is_host(ip: str) -> bool:
    try:
      addr = ipaddress.ip_address(ip)
    except ValueError:
      return False
    if addr not in network:
      return False
    if total_hosts == network.num_addresses:
      return True
    return addr not in (network.network_address, network.broadcast_address)

  gateway_reserved = bool(gateway) and is_host(gateway)
  used_hosts = {ip for ip in used_ips if is_host(ip)}
  occupied = used_hosts | ({gateway} if gateway_reserved else set())
  usable = total_hosts - (1 if gateway_reserved else 0)
  used = len(used_hosts - ({gateway} if gateway_reserved else set()))
  return {
    "total_hosts": total_hosts,
    "usable_ips": max(usable, 0),
    "used_ips": used,
    "free_ips": max(total_hosts - len(occupied), 0),
  }


def get_reserved_ips(cidr: str, gateway: Optional[str]) -> Set[str]:
  """IPs que nunca se ofrecen como libres: red, broadcast y gateway."""
  reserved: Set[str] = set()
  try:
    network = ipaddress.ip_network(cidr, strict=False)
    reserved.add(str(network.network_address))
    reserved.add(str(network.broadcast_address))
  except ValueError:
    pass
  if gateway:
    reserved.add(gateway)
  return reserved


def get_free_ips_in_subnet(
  db: Session,
  subnet_id: int,
  cidr: str,
  limit: int = 0,
  gateway: Optional[str] = None,
) -> List[str]:
  """Get list of free (unassigned) IPs in a subnet, excluding the gateway"""
  all_ips = get_all_ips_in_subnet(cidr)
  used_ips = get_used_ips_in_subnet(db, subnet_id)
  if gateway:
    used_ips = used_ips | {gateway}
  free_ips = [ip for ip in all_ips if ip not in used_ips]
  if limit > 0:
    return free_ips[:limit]
  return free_ips


def is_ip_in_subnet(ip: str, cidr: str) -> bool:
  """Check if an IP address belongs to a subnet"""
  try:
    return ipaddress.ip_address(ip) in ipaddress.ip_network(cidr, strict=False)
  except ValueError:
    return False


def get_subnet_info(cidr: str) -> dict:
  """Get information about a subnet"""
  try:
    network = ipaddress.ip_network(cidr, strict=False)
    return {
      "network_address": str(network.network_address),
      "broadcast_address": str(network.broadcast_address),
      "netmask": str(network.netmask),
      "prefix_length": network.prefixlen,
      "total_hosts": network.num_addresses - 2 if network.prefixlen < 31 else network.num_addresses,
    }
  except ValueError:
    return {}


def ping_host(ip: str, timeout: int = 2) -> Dict:
  """Ping a single host and return result"""
  param_count = "-n" if platform.system().lower() == "windows" else "-c"
  param_timeout = "-w" if platform.system().lower() == "windows" else "-W"
  # On Windows, -w is in milliseconds
  timeout_value = str(timeout * 1000) if platform.system().lower() == "windows" else str(timeout)

  try:
    result = subprocess.run(
      ["ping", param_count, "1", param_timeout, timeout_value, ip],
      capture_output=True,
      text=True,
      timeout=timeout + 3
    )

    online = result.returncode == 0
    latency_ms = None

    if online:
      # Parse latency from ping output
      if platform.system().lower() == "windows":
        match = re.search(r"tiempo[=<](\d+)ms", result.stdout)
        if not match:
          match = re.search(r"time[=<](\d+)ms", result.stdout)
      else:
        match = re.search(r"time=(\d+\.?\d*)\s*ms", result.stdout)

      if match:
        latency_ms = float(match.group(1))

    return {
      "ip": ip,
      "online": online,
      "latency_ms": latency_ms,
      "error": None
    }
  except subprocess.TimeoutExpired:
    return {
      "ip": ip,
      "online": False,
      "latency_ms": None,
      "error": "Timeout"
    }
  except Exception as e:
    return {
      "ip": ip,
      "online": False,
      "latency_ms": None,
      "error": str(e)
    }


def ping_multiple_hosts(ips: List[str], max_workers: int = 20, timeout: int = 2) -> List[Dict]:
  """Ping multiple hosts in parallel"""
  results = []
  with ThreadPoolExecutor(max_workers=max_workers) as executor:
    futures = {executor.submit(ping_host, ip, timeout): ip for ip in ips}
    for future in as_completed(futures):
      results.append(future.result())
  # Sort by IP for consistent ordering
  results.sort(key=lambda x: [int(p) for p in x["ip"].split(".")])
  return results
