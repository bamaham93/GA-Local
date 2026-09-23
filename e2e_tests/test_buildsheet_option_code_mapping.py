import ast
from pathlib import Path


def _load_option_code_mapping() -> dict[str, str]:
    source_path = Path("greenacres/inventory/buildsheet_tool.py")
    module = ast.parse(source_path.read_text(encoding="utf-8"))

    for node in module.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "OPTION_CODE_TO_FORM_KEY"
                ):
                    return ast.literal_eval(node.value)

    raise AssertionError("OPTION_CODE_TO_FORM_KEY assignment not found")


def test_floor_and_joist_codes_are_mapped_to_existing_bubbles():
    mapping = _load_option_code_mapping()

    assert mapping["SOTF"] == "PT Floor"
    assert mapping["SO12OC"] == "J12"
    assert mapping["SO8OC"] == "J8"
    assert mapping["SOJ12"] == "J12"
    assert mapping["SOJ8"] == "J8"
    assert mapping["SOJ12OC"] == "J12"
    assert mapping["SOJ8OC"] == "J8"


def test_floor_and_joist_codes_are_uppercase_keys():
    mapping = _load_option_code_mapping()

    floor_and_joist_codes = [
        code for code, bubble in mapping.items() if bubble in {"PT Floor", "J12", "J8"}
    ]

    assert floor_and_joist_codes
    assert all(code == code.upper() for code in floor_and_joist_codes)


def test_deluxe_door_codes_map_to_new_england_bubble():
    mapping = _load_option_code_mapping()

    for code in ["SONED3", "SONEDD4", "SODDD5", "SONEDDD6"]:
        assert mapping[code] == "New England Door"
