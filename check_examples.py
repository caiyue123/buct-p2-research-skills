"""Exercise the contract checker in each local work. Python 3.10+, no network."""
from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import json


def check(entry):
    module=importlib.util.spec_from_file_location("delivery",entry/"verify_result.py")
    v=importlib.util.module_from_spec(module)
    module.loader.exec_module(v)
    with TemporaryDirectory() as td:
        work=Path(td)
        output=work/"out"
        output.mkdir()
        case=work/"case.json"
        def accepts(spec,result):
            case.write_text(json.dumps(dict(case_id="lab",output_contract=spec)),encoding="utf8")
            (output/"result.json").write_text(json.dumps(dict(case_id="lab",**result)),encoding="utf8")
            try:
                v.check(case,output)
            except ValueError:
                return False
            return True
        item=dict(type="object",required=["seconds"],properties=dict(seconds=dict(type="integer",minimum=1)))
        spec=dict(properties=dict(pages=dict(type="array",minItems=1,items=item)),required=["pages"])
        if not accepts(spec,dict(pages=[dict(seconds=1)])):
            raise AssertionError("valid example rejected")
        for pages in ([],[{}],[dict(seconds=True)],[dict(seconds=0)]):
            if accepts(spec,dict(pages=pages)):
                raise AssertionError("invalid page accepted")
        for k,name in [("editable_source","invalid.pptx"),("export_artifact","invalid.pdf")]:
            (output/name).write_bytes(b"deliberately malformed")
            if accepts([k],{k:name}):
                raise AssertionError("broken document accepted")


if __name__=="__main__":
    entries=sorted(f.parent for f in Path(__file__).resolve().parent.glob("*/SKILL.md"))
    if len(entries)!=9:
        raise SystemExit("expected nine skills")
    for folder in entries:
        check(folder)
        print(folder.name,"valid example accepted, 6 invalid examples rejected")
