"""ResourceProvider —— 所有资源来源的统一接口（六个方法，构建指令给定）。

    search(query, filters)       找资源
    get_resource(id)             取一条
    get_metadata(id)             取元数据（不下载）
    get_account_status()         这个来源上"我"的账号状态（如适用）
    get_download_options(id)     有哪些下载方式 + 有哪些门槛（**不执行下载**）
    health_check()               现在能不能用（不可用就如实说，别硬撑）

设计约束：Provider 是**纯查询**的。要登录、要下载、要动账号的事都不在这里做。
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class ProviderUnavailable(RuntimeError):
    """来源现在用不了 —— 这不是崩溃，是要如实上报的情况（附行动建议）。"""


class ResourceProvider(ABC):
    id: str = "base"
    title: str = "基础 Provider"
    kind: str = "generic"        # tracker / library / streaming …

    # ---- 六个方法 ----
    @abstractmethod
    def search(self, query: str, filters: dict | None = None) -> list:
        raise NotImplementedError

    @abstractmethod
    def get_resource(self, resource_id: str):
        raise NotImplementedError

    @abstractmethod
    def get_metadata(self, resource_id: str) -> dict:
        raise NotImplementedError

    @abstractmethod
    def get_account_status(self) -> dict:
        raise NotImplementedError

    @abstractmethod
    def get_download_options(self, resource_id: str) -> dict:
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> dict:
        raise NotImplementedError

    # ---- 便利 ----
    def describe(self) -> dict:
        return {"id": self.id, "title": self.title, "kind": self.kind,
                "health": self.health_check()}


class ProviderRegistry:
    def __init__(self):
        self._providers: dict[str, ResourceProvider] = {}

    def register(self, provider: ResourceProvider) -> ResourceProvider:
        self._providers[provider.id] = provider
        return provider

    def get(self, provider_id: str) -> ResourceProvider:
        if provider_id not in self._providers:
            raise KeyError(f"没有这个 provider：{provider_id}"
                           f"（可用：{', '.join(sorted(self._providers))}）")
        return self._providers[provider_id]

    def all(self) -> list[ResourceProvider]:
        return [self._providers[k] for k in sorted(self._providers)]

    def ids(self) -> list[str]:
        return sorted(self._providers)

    def health_all(self) -> list[dict]:
        out = []
        for provider in self.all():
            try:
                health = provider.health_check()
            except Exception as exc:                                  # noqa: BLE001
                health = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
            out.append({"id": provider.id, "title": provider.title, "kind": provider.kind,
                        **health})
        return out

    def search(self, query: str, *, providers: list[str] | None = None,
               filters: dict | None = None, limit: int = 20) -> dict:
        """跨 provider 搜索。**一个来源失败不影响其它来源**，失败原因照实返回。"""
        results, errors = [], []
        for provider in self.all():
            if providers and provider.id not in providers:
                continue
            try:
                hits = provider.search(query, filters)
                results.extend(hits)
            except ProviderUnavailable as exc:
                errors.append({"provider": provider.id, "reason": str(exc)})
            except Exception as exc:                                  # noqa: BLE001
                errors.append({"provider": provider.id,
                               "reason": f"{type(exc).__name__}: {exc}"})
        results.sort(key=lambda r: (-int(getattr(r, "seeders", 0) or 0), str(r.title)))
        return {"query": query, "count": len(results), "resources": results[:limit],
                "errors": errors}

