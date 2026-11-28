---
name: julia-testing-guidelines
description: Testing guidelines for Julia packages covering SafeTestsets structure, scoped function imports in testsets, running test suites, verifying Kaimon background task outputs, two-step TestEnv activation, and test stdout capture workarounds. Use when writing, running, or debugging Julia tests.
---

# Testing Guidelines

## SafeTestsets

Use SafeTestsets package in the test suite, except when working on legacy package. Do not put any actual testing code into "runtests.jl" file, but follow the usage example:

```julia
using SafeTestsets

@safetestset "Demo Data Functions" include("demo_data_test.jl")
@safetestset "Data Transformations" include("data_transformations_test.jl")
```

The included file is thus already a Testset - do not wrap **all** its contents into a `@testset` block. Where appropriate you can group the tests into `@testset` blocks, but do not nest them further.

## Function Imports in Testsets

Instead of calling qualified identifiers (e.g., `Package.foo`), import the specific functions to be tested directly inside their corresponding `@testset` block scope:

```julia
@testset "my_function" begin
    using OurCurrentProject: my_function

    @test my_function(args...) == expected
end
```

## Running Tests

For running the complete test suite, use Kaimon's `run_tests` tool, or Kaimon's `ex` tool (e.g., `using Pkg; Pkg.test()`). 

**CRITICAL: Verifying Background Task Success**
When Kaimon promotes a long-running test or precompilation task to a background job, the `check_eval` tool will eventually report `completed`. **"Completed" only means the process finished executing, NOT that the tests passed or compiled successfully.** You must explicitly fetch and read the terminal output (e.g. using `agent_output` or `agent_status`) to verify that no exceptions were thrown and that tests actually passed.

## TestEnv

Using **TestEnv** can be advantageous in testing, especially when debugging just some specific tests. Recommended workflow for testing just the test group in one test file through Kaimon MCP (`ex`):

Due to Julia's macro expansion behavior, you must split this into **two separate `ex` evaluations** so that `@safetestset` is not expanded before `TestEnv.activate` resolves the test dependencies.

**Evaluation 1 (Activate Test Environment):**
```julia
using Pkg
using OurCurrentProject
@usingany TestEnv
TestEnv.activate("OurCurrentProject")
```

**Evaluation 2 (Run test and restore environment):**
```julia
using SafeTestsets
res = @safetestset "Demo Data Functions" include("full-path-to/demo_data_test.jl")
Pkg.activate(".") # Do not forget returning back into the same environment
res
```

### Kaimon Subprocess Workaround (Only when test output must be completely captured)

Kaimon's `run_tests` intercepts the test logger and suppresses raw `println` standard output.
If you explicitly need to capture and verify raw standard output from a test process, use this workaround to run the process *outside* the IDE sandbox by routing it through Kaimon's `ex` tool and redirecting the output to a log file:

```julia
run(pipeline(ignorestatus(`julia --project -e "using Pkg; Pkg.test()"`), stdout="test_output.log", stderr="test_output.log"))
```

