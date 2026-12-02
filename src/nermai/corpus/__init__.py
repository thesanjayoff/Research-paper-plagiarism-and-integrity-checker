from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ResumeState
from nermai.corpus.build import build_index_from_plugin

PLUGIN_REGISTRY = {}


def _register_plugins() -> None:
    if PLUGIN_REGISTRY:
        return
    from nermai.corpus.arxiv import ArxivPlugin
    from nermai.corpus.core import COREPlugin
    from nermai.corpus.demo import DemoCorpusPlugin
    from nermai.corpus.pmc import PMCPlugin
    from nermai.corpus.plos import PLOSPlugin
    from nermai.corpus.s2orc import S2ORCPlugin
    from nermai.corpus.wikipedia import WikipediaPlugin

    for cls in (DemoCorpusPlugin, WikipediaPlugin, PLOSPlugin, ArxivPlugin, PMCPlugin, COREPlugin, S2ORCPlugin):
        PLUGIN_REGISTRY[cls.name] = cls


def get_plugin(name: str) -> CorpusPlugin:
    _register_plugins()
    if name not in PLUGIN_REGISTRY:
        raise KeyError(f"Unknown corpus plugin '{name}'. Known: {sorted(PLUGIN_REGISTRY)}")
    return PLUGIN_REGISTRY[name]()


def list_plugins() -> list[str]:
    _register_plugins()
    return sorted(PLUGIN_REGISTRY)


__all__ = [
    "CorpusDocument", "CorpusPlugin", "LicenceInfo", "ResumeState",
    "build_index_from_plugin", "get_plugin", "list_plugins",
]
