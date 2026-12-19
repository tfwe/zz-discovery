use std::io::{self, Read};
use std::process::ExitCode;
use std::time::Instant;

use serde::{Deserialize, Serialize};
use zz_solver::cube::Cube5c5e;
use zz_solver::enumerator::enumerate_spec;
use zz_solver::solver::{solve_spec, SolveConfig};
use zz_solver::spec::IntermediateStateSpec;

#[derive(Deserialize)]
struct ApplyRequest {
    alg: String,
}

#[derive(Serialize)]
struct ApplyResponse {
    cp: [u8; 5],
    co: [u8; 5],
    ep: [u8; 5],
    eo: [u8; 5],
}

fn default_budget() -> usize {
    220
}

fn default_top_k() -> usize {
    3
}

fn default_slack() -> usize {
    1
}

fn default_max_depth() -> usize {
    18
}

fn default_max_nodes() -> usize {
    10_000_000
}

#[derive(Deserialize)]
struct EnumerateRequest {
    spec: IntermediateStateSpec,
    #[serde(default = "default_budget")]
    hard_alg_budget: usize,
}

#[derive(Serialize)]
struct EnumerateResponse {
    step1_case_count: usize,
    step2_case_count: usize,
    total_cases: usize,
    step1_skip_rate: f64,
    step2_skip_rate: f64,
    pruned: bool,
    elapsed_ms: u128,
}

#[derive(Deserialize)]
struct SolveRequest {
    spec: IntermediateStateSpec,
    #[serde(default = "default_budget")]
    hard_alg_budget: usize,
    #[serde(default = "default_top_k")]
    top_k: usize,
    #[serde(default = "default_slack")]
    slack: usize,
    #[serde(default = "default_max_depth")]
    max_depth: usize,
    #[serde(default = "default_max_nodes")]
    max_nodes: usize,
    #[serde(default)]
    max_cases_per_step: Option<usize>,
}

#[derive(Serialize)]
struct SolveResponse {
    pruned: bool,
    step1_case_count: usize,
    step2_case_count: usize,
    step1_skip_rate: f64,
    step2_skip_rate: f64,
    step1_solved: Vec<zz_solver::solver::SolvedCase>,
    step2_solved: Vec<zz_solver::solver::SolvedCase>,
    elapsed_ms: u128,
}

fn run() -> Result<String, String> {
    let subcmd = std::env::args()
        .nth(1)
        .ok_or_else(|| "Usage: zz-solver <apply|enumerate|solve>".to_string())?;

    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|e| format!("Failed to read stdin: {}", e))?;

    let start = Instant::now();

    match subcmd.as_str() {
        "apply" => {
            let req: ApplyRequest =
                serde_json::from_str(&input).map_err(|e| format!("Invalid JSON: {}", e))?;
            let state = Cube5c5e::solved().apply_alg(&req.alg)?;
            let resp = ApplyResponse {
                cp: state.active_cp(),
                co: state.active_co(),
                ep: state.active_ep(),
                eo: state.active_eo(),
            };
            serde_json::to_string(&resp).map_err(|e| format!("Serialization error: {}", e))
        }
        "enumerate" => {
            let req: EnumerateRequest =
                serde_json::from_str(&input).map_err(|e| format!("Invalid JSON: {}", e))?;
            let res = enumerate_spec(&req.spec, req.hard_alg_budget)?;
            let resp = EnumerateResponse {
                step1_case_count: res.step1_case_count,
                step2_case_count: res.step2_case_count,
                total_cases: res.total_cases,
                step1_skip_rate: res.step1_skip_rate,
                step2_skip_rate: res.step2_skip_rate,
                pruned: res.pruned,
                elapsed_ms: start.elapsed().as_millis(),
            };
            serde_json::to_string(&resp).map_err(|e| format!("Serialization error: {}", e))
        }
        "solve" => {
            let req: SolveRequest =
                serde_json::from_str(&input).map_err(|e| format!("Invalid JSON: {}", e))?;
            let cfg = SolveConfig {
                top_k: req.top_k,
                slack: req.slack,
                max_depth: req.max_depth,
                max_nodes: req.max_nodes,
            };
            let res = solve_spec(
                &req.spec,
                req.hard_alg_budget,
                &cfg,
                req.max_cases_per_step,
            )?;
            let resp = SolveResponse {
                pruned: res.pruned,
                step1_case_count: res.step1_case_count,
                step2_case_count: res.step2_case_count,
                step1_skip_rate: res.step1_skip_rate,
                step2_skip_rate: res.step2_skip_rate,
                step1_solved: res.step1_solved,
                step2_solved: res.step2_solved,
                elapsed_ms: start.elapsed().as_millis(),
            };
            serde_json::to_string(&resp).map_err(|e| format!("Serialization error: {}", e))
        }
        other => Err(format!(
            "Unknown subcommand {:?}; expected apply, enumerate, or solve",
            other
        )),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(out) => {
            println!("{}", out);
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("error: {}", err);
            ExitCode::FAILURE
        }
    }
}
