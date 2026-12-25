"""Global search schemas"""
from pydantic import BaseModel
from typing import Optional, List


class SearchResult(BaseModel):
  type: str  # device, interface, subnet, location, sector, instalacion, switch, vlan
  id: int
  title: str
  subtitle: Optional[str] = None
  url: str  # Frontend navigation URL
  match_field: str  # Which field matched
  match_value: str  # The matched value


class SearchResponse(BaseModel):
  query: str
  total: int
  results: List[SearchResult]
