"""Manejador de excepciones del loop (ver ignore_client_connection_resets)."""
import asyncio

from app.main import ignore_client_connection_resets


class FakeLoop:
  def __init__(self):
    self.forwarded = []

  def default_exception_handler(self, context):
    self.forwarded.append(context)


WINDOWS_RESET = {
  "message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
  "exception": ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host"),
  "handle": "<Handle _ProactorBasePipeTransport._call_connection_lost(None)>",
}


def test_client_connection_reset_is_silenced():
  loop = FakeLoop()
  ignore_client_connection_resets(loop, WINDOWS_RESET)
  assert loop.forwarded == []


def test_other_errors_still_reach_the_default_handler():
  loop = FakeLoop()
  other_place = {**WINDOWS_RESET, "handle": "<Handle mi_tarea()>", "message": "Exception in callback mi_tarea()"}
  real_bug = {"message": "Task exception was never retrieved", "exception": ValueError("bug")}
  for context in (other_place, real_bug):
    ignore_client_connection_resets(loop, context)
  assert loop.forwarded == [other_place, real_bug]


def test_lifespan_installs_the_handler(monkeypatch):
  import app.main as main_module

  monkeypatch.setattr(main_module, "start_scheduler", lambda: None)
  monkeypatch.setattr(main_module, "shutdown_scheduler", lambda: None)

  async def handler_during_lifespan():
    async with main_module.lifespan(main_module.app):
      return asyncio.get_running_loop().get_exception_handler()

  assert asyncio.run(handler_during_lifespan()) is ignore_client_connection_resets
