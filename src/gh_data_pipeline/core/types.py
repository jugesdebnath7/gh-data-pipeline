# src/gh_data_pipeline/utils/data_types.py

from typing import Literal, TypeAlias


JSON: TypeAlias = (
    dict[str, "JSON"]
    | list["JSON"]
    | str
    | int
    | float
    | bool
    | None
)

HTTPMethod: TypeAlias = Literal[
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
]