"""工作台和业务路由共用的仓储错误映射与输入文本校验。"""

from contextlib import contextmanager
from typing import Annotated, Literal, Self

from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel, Field, model_validator

from backend.repositories.base import RepositoryError


@contextmanager
def repository_errors():
    """仅转换仓储定义的业务错误和记录缺失异常，保留其他异常的类型及调用栈。"""
    try:
        yield
    except RepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def strip_to_required(value: str, error_msg: str = "不能为空") -> str:
    """去除首尾空白并校验非空。"""
    value = value.strip()
    if not value:
        raise ValueError(error_msg)
    return value


def collapse_whitespace_required(value: str) -> str:
    """压缩连续空白为单空格并校验非空。"""
    return strip_to_required(" ".join(value.split()))


# 长度约束先作用于原始输入，标题压缩连续空白，正文保留内部段落。
WorkbenchTitle = Annotated[
    str, Field(min_length=1, max_length=120), AfterValidator(collapse_whitespace_required)
]
ProjectMemoryCategory = Literal[
    "background", "goal", "constraint", "preference", "conclusion", "other"
]
ProjectMemoryContent = Annotated[
    str, Field(min_length=1, max_length=10000), AfterValidator(strip_to_required)
]


class UpdateRequest(BaseModel):
    """局部更新至少要指定一个已知字段，是否允许显式清空由具体模型决定。"""

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("至少提供一个要更新的字段")
        return self
