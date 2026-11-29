# Collect EdU quantitation from every config_quant_*.yml in this folder into one CSV.
# Run from the analysis folder:  Rscript quant_summary.R
#
# Values come from facspseudocolor::build_edu_pseudocolor_output_contract(), the
# same tables the quant_*.html reports plot. Nothing is recalculated here.
suppressMessages(library(facspseudocolor))

configs <- sort(Sys.glob("config_quant_*.yml"))
if (!length(configs)) stop("No config_quant_*.yml found in ", getwd())

rows <- list()
for (cfg in configs) {
  analysis <- suppressWarnings(analyze_facs_experiment(read_facs_config(cfg)))
  report <- build_edu_pseudocolor_output_contract(analysis)

  pick <- function(df, cols) df[, intersect(cols, names(df)), drop = FALSE]
  relcol <- function(df) if ("reference_relative_intensity" %in% names(df))
    df$reference_relative_intensity else NA_real_

  # Overall S: % EdU+ among eligible Single Cells in 2N-4N, and the EdU level
  # of all computed-positive cells.
  pos <- report$positivity$overall_2to4n_biological_replicate
  int <- report$intensity$overall_biological_replicate
  int$rel <- relcol(int)
  overall <- merge(
    pick(pos, c("replicate", "condition", "condition_index",
                "two_to_four_n_edu_positive_pct", "numerator_n", "denominator_n",
                "metric_status")),
    pick(int, c("replicate", "condition", "positive_population_edu_bgsub_median",
                "rel", "metric_status")),
    by = c("replicate", "condition"), suffixes = c("_pct", "_level"))
  rows[[length(rows) + 1]] <- data.frame(
    group = overall$replicate, condition = overall$condition,
    condition_index = overall$condition_index,
    region = "Overall S (2N-4N)", region_index = 0L,
    dna_min = NA_real_, dna_max = NA_real_,
    pct_edu_positive = overall$two_to_four_n_edu_positive_pct,
    n_edu_positive = overall$numerator_n, n_cells = overall$denominator_n,
    edu_median_bgsub = overall$positive_population_edu_bgsub_median,
    edu_relative_to_reference = overall$rel,
    status_pct = overall$metric_status_pct,
    status_level = overall$metric_status_level,
    source_config = cfg, stringsAsFactors = FALSE)

  # Early / Mid / Late S regions.
  posr <- report$positivity$regional_biological_replicate
  intr <- report$intensity$regional_biological_replicate
  intr$rel <- relcol(intr)
  regional <- merge(
    pick(posr, c("replicate", "condition", "condition_index", "region_label",
                 "region_index", "dna_interval_min", "dna_interval_max",
                 "regional_edu_positive_pct", "numerator_n", "denominator_n",
                 "metric_status")),
    pick(intr, c("replicate", "condition", "phase_index",
                 "positive_cell_regional_edu_bgsub_median", "rel", "metric_status")),
    by.x = c("replicate", "condition", "region_index"),
    by.y = c("replicate", "condition", "phase_index"),
    suffixes = c("_pct", "_level"))
  rows[[length(rows) + 1]] <- data.frame(
    group = regional$replicate, condition = regional$condition,
    condition_index = regional$condition_index,
    region = regional$region_label, region_index = regional$region_index,
    dna_min = regional$dna_interval_min, dna_max = regional$dna_interval_max,
    pct_edu_positive = regional$regional_edu_positive_pct,
    n_edu_positive = regional$numerator_n, n_cells = regional$denominator_n,
    edu_median_bgsub = regional$positive_cell_regional_edu_bgsub_median,
    edu_relative_to_reference = regional$rel,
    status_pct = regional$metric_status_pct,
    status_level = regional$metric_status_level,
    source_config = cfg, stringsAsFactors = FALSE)
}

out <- do.call(rbind, rows)
out <- out[order(out$group, out$region_index, out$condition_index), ]
out$condition_index <- NULL
out$region_index <- NULL
write.csv(out, "edu_quantitation_summary.csv", row.names = FALSE)
cat("Wrote edu_quantitation_summary.csv (", nrow(out), " rows)\n", sep = "")
