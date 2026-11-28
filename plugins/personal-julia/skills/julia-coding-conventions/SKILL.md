---
name: julia-coding-conventions
description: Coding conventions for Julia and package development covering Blue Style, function signatures, concise and SciML-style docstrings, syntax rules (NamedTuples, kwargs, return statements), formatting, and typed globals. Use when writing, modifying, or reviewing Julia code, or when the user asks to recall Julia coding conventions.
---

# Coding Conventions

## General Rules

### Blue Style
Generally, keep to the [Blue Style](https://github.com/JuliaDiff/BlueStyle/blob/master/README.md). However, according to Blue Style itself, "Consistency within a project is more important". When in doubt about which rules to apply in a specific project, ask the user. Furthermore, the rules specified below take precedence.

### Note on Forks

When working on a forked project, its own explicit or implicit coding conventions take precedence over the ones listed above.

## Specific Rules

### Function Signatures 

Unless technically required (e.g., for multiple dispatch), do not supply argument types in the function definition. If specifying types, do not overspecify (e.g., use `Real` instead of `Float64` if appropriate).

### Docstrings

Specify expected types in the docstring signature and explicitly show the return type. Skip boilerplate sections (like `# Arguments` or `# Returns`) if the behavior is obvious. For self-explanatory functions or simple one-liners, provide a brief one-line docstring or omit it entirely.

If all methods of a function defined within the package are grouped in a single source file, provide a single docstring covering all of them. If they are scattered across multiple source files, discuss with the user how to proceed.

#### Example of a concise docstring:
```julia
"""
    foo(x::Real) -> Real

Square the value `x`.
"""
function foo(x)
    return x^2
end
```

#### Example of a comprehensive docstring (SciML style based):
```julia
"""
    divide_values(x::Real, y::Real=1.0; safe::Bool=true) -> Union{Real, Nothing}

Divide `x` by `y`.

# Arguments
- `x::Real`: The numerator.
- `y::Real=1.0`: The denominator.

# Keyword Arguments
- `safe::Bool=true`: If true, returns `nothing` when `y` is zero instead of throwing an error.

# Returns
- `Real`: The result of `x / y`.
- `Nothing`: Returned if `safe=true` and `y == 0`.

# Throws
- `DivideError`: If `safe=false` and `y == 0`.
"""
function divide_values(x, y; safe=true)
    if y == 0
        safe ? (return nothing) : throw(DivideError())
    end
    return x / y
end
```

### Syntax

- Always start `NamedTuple`s with a semicolon.
- Always use a semicolon before keyword arguments in function calls.
- Always use explicit `return foo` / `return nothing` statements where applicable.
- If a function should return multiple values, return them encapsulated in a single `NamedTuple`.

#### Example:
```julia
# Good: Semicolons used before NamedTuple and kwargs
state = (; x = 1, y = 2)
foo(a, b; kwarg1 = 1, kwarg2 = 2)
```

### Formatting

If a Tuple, function argument list, or other comma-separated list spans multiple lines, always add a trailing comma after the last item.

Example:
```julia
items = (
    item1,
    item2,
    item3,  # trailing comma
)
```

### Typed Globals

Although global variables used to be frowned upon in Julia, typed globals incur little performance cost and can be used where convenient.

