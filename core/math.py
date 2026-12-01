import ast
import math
import operator

BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
    ast.Pow: operator.pow,
}


def calculate(expression):
    if len(expression) > 180:
        raise ValueError("Expression is too long.")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        if len(list(ast.walk(tree))) > 60:
            raise ValueError("Too many operations.")

        def visit(node):
            if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                value = node.value
            elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
                value = visit(node.operand) * (1 if isinstance(node.op, ast.UAdd) else -1)
            elif isinstance(node, ast.BinOp) and type(node.op) in BINARY:
                lhs, rhs = visit(node.left), visit(node.right)
                if isinstance(node.op, ast.Pow) and abs(rhs) > 16:
                    raise ValueError("Exponents must be between -16 and 16.")
                value = BINARY[type(node.op)](lhs, rhs)
            else:
                raise ValueError("Use numbers, parentheses and arithmetic operators.")
            if type(value) not in (int, float) or abs(value) > 1e100 or not math.isfinite(value):
                raise ValueError("Result is outside the supported range.")
            return value

        return visit(tree.body)
    except (SyntaxError, ArithmeticError) as exc:
        raise ValueError("Invalid arithmetic expression.") from exc
