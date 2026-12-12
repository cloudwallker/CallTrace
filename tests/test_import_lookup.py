from calltrace.core.models import Project, SourceUnit
from calltrace.core.resolution import Resolver


def test_directory_indexes_preserve_ambiguity_and_source_order():
    source = SourceUnit("src/main.ts", "typescript", "main")
    first = SourceUnit("src/view/index.jsx", "javascript", "view")
    second = SourceUnit("src/view/index.mjs", "javascript", "view")
    resolver = Resolver(Project([source, first, second]))
    assert resolver.imported_units(source, "./view") == [first, second]
    assert resolver.imported_units(source, "./view/index.mjs") == [second]
    assert resolver.imported_units(source, "view") == []


def test_relative_python_and_go_lookups_do_not_leak_between_languages():
    source = SourceUnit("pkg/main.py", "python", "pkg.main")
    target = SourceUnit("pkg/item.py", "python", "pkg.item")
    go = SourceUnit("pkg/item.go", "go", "pkg.item")
    resolver = Resolver(Project([source, go, target], go_module="example.org/demo"))
    assert resolver.imported_units(source, ".item") == [target]
    assert resolver.imported_units(go, "example.org/demo/pkg") == [go]
    assert resolver.imported_units(go, "example.org/demo2/pkg") == []
