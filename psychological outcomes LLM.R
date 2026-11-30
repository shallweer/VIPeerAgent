# ============================================================
# 重复测量数据的线性混合效应模型分析
# 数据文件：VIPeer Agent.xlsx
# 模型：结局变量 ~ Time + (1 | ID)
# ============================================================


# ============================================================
# 1. 安装并加载必要的R包
# ============================================================

# 本次分析实际需要的包
required_packages <- c(
  "readxl",       # 读取Excel文件
  "lme4",         # 建立混合效应模型
  "lmerTest",     # 为lmer模型提供P值
  "emmeans",      # 估计边际均值和事后比较
  "ggplot2",      # 绘图
  "dplyr",        # 数据整理
  "multcomp",     # 显著性字母分组
  "multcompView", # 显著性字母分组
  "TH.data"       # multcomp依赖包
)

# 找出尚未安装的包
missing_packages <- setdiff(
  required_packages,
  rownames(installed.packages())
)

# 只安装缺失的包
if (length(missing_packages) > 0) {
  install.packages(
    missing_packages,
    dependencies = TRUE,
    repos = "https://cloud.r-project.org"
  )
}

# 加载R包
library(readxl)
library(lme4)
library(lmerTest)
library(emmeans)
library(ggplot2)
library(dplyr)
library(multcomp)
library(multcompView)


# ============================================================
# 2. 设置文件路径
# ============================================================

# Excel文件所在文件夹
work_dir <- "C:/Users/Lenovo/Desktop"

# Excel文件完整路径
file_path <- file.path(
  work_dir,
  "VIPeer Agent.xlsx"
)

# Excel工作表名称
# 如果实际工作表不叫Sheet1，请修改这里
sheet_name <- "Sheet1"

# 结果输出文件夹
output_dir <- file.path(
  work_dir,
  "LMM_results"
)

# 如果结果文件夹不存在，则自动创建
if (!dir.exists(output_dir)) {
  dir.create(
    output_dir,
    recursive = TRUE
  )
}

# 检查Excel文件是否存在
if (!file.exists(file_path)) {
  stop(
    "没有找到Excel文件：",
    file_path
  )
}

# 查看Excel中包含哪些工作表
available_sheets <- excel_sheets(file_path)

# 检查指定的工作表是否存在
if (!sheet_name %in% available_sheets) {
  stop(
    "Excel中没有名为“",
    sheet_name,
    "”的工作表。可用工作表为：",
    paste(available_sheets, collapse = ", ")
  )
}


# ============================================================
# 3. 读取数据
# ============================================================

# 从指定Excel工作表读取数据
dat <- read_excel(
  path = file_path,
  sheet = sheet_name
)

# 查看数据前6行
print(head(dat))

# 查看各变量的数据类型
str(dat)


# ============================================================
# 4. 设置结局变量和显示名称
# ============================================================

# 需要分析的六个结局变量
# 这些名称必须与Excel中的列名完全一致
outcomes <- c(
  "BSI",
  "PSSS",
  "WLEIS",
  "ASLEC",
  "CDRISC",
  "CSISSFC"
)

# 每个变量在图中的显示名称
outcome_labels <- c(
  BSI     = "Psychological symptom severity",
  PSSS    = "Perceived social support",
  WLEIS   = "Emotional intelligence",
  ASLEC   = "Stressful life events",
  CDRISC  = "Psychological resilience",
  CSISSFC = "Coping strategies"
)

# 数据必须包含的全部变量
required_variables <- c(
  "ID",
  "Time",
  outcomes
)

# 检查是否存在缺失的变量
missing_variables <- setdiff(
  required_variables,
  names(dat)
)

# 如果Excel中缺少变量，则停止分析
if (length(missing_variables) > 0) {
  stop(
    "Excel中缺少以下变量：",
    paste(missing_variables, collapse = ", "),
    "。请检查Excel表头的拼写和大小写。"
  )
}


# ============================================================
# 5. 检查结局变量是否为数值型
# ============================================================

# 检查六个结局变量的数据类型
numeric_check <- vapply(
  dat[outcomes],
  is.numeric,
  logical(1)
)

# 找出不是数值型的结局变量
non_numeric_outcomes <- outcomes[!numeric_check]

# 如果存在非数值型变量，则停止分析
if (length(non_numeric_outcomes) > 0) {
  stop(
    "以下结局变量不是数值型：",
    paste(non_numeric_outcomes, collapse = ", "),
    "。请检查Excel中是否混入文字、单位或特殊符号。"
  )
}


# ============================================================
# 6. 设置ID和Time的变量类型
# ============================================================

# 将ID转换为因子
# ID表示不同受试者，不能作为连续数值使用
dat$ID <- factor(dat$ID)

# 先将Time统一转换为字符，方便检查实际取值
time_raw <- trimws(
  as.character(dat$Time)
)

# 找出非缺失的Time取值
observed_time <- unique(
  na.omit(time_raw)
)

# 情况1：Time在Excel中保存为0、1、2、3、4
if (all(observed_time %in% as.character(0:4))) {
  
  dat$Time <- factor(
    time_raw,
    levels = as.character(0:4),
    labels = paste0("T", 0:4)
  )
  
  # 情况2：Time在Excel中已经保存为T0、T1、T2、T3、T4
} else if (all(observed_time %in% paste0("T", 0:4))) {
  
  dat$Time <- factor(
    time_raw,
    levels = paste0("T", 0:4)
  )
  
  # 情况3：Time使用了其他命名方式
} else {
  
  # 按Time在Excel中第一次出现的顺序设置因子水平
  dat$Time <- factor(
    time_raw,
    levels = observed_time
  )
  
  warning(
    "Time不是0–4或T0–T4格式，",
    "目前按照它在Excel中第一次出现的顺序排列：",
    paste(observed_time, collapse = ", "),
    call. = FALSE
  )
}

# 显示最终时间点顺序
message(
  "Time的最终顺序为：",
  paste(levels(dat$Time), collapse = " → ")
)


# ============================================================
# 7. 定义单个结局变量的分析函数
# ============================================================

analyse_one_outcome <- function(outcome, dat, output_dir) {
  
  # ----------------------------------------------------------
  # 7.1 提取当前结局变量的有效数据
  # ----------------------------------------------------------
  
  # 只保留ID、Time和当前结局变量均不缺失的观测
  complete_rows <- complete.cases(
    dat[, c("ID", "Time", outcome)]
  )
  
  analysis_data <- dat[complete_rows, ]
  
  # 删除筛选后没有使用的因子水平
  analysis_data <- droplevels(analysis_data)
  
  # 计算因缺失值排除的观测数
  removed_rows <- sum(!complete_rows)
  
  message(
    outcome,
    "：因缺失值排除 ",
    removed_rows,
    " 条观测；最终纳入 ",
    nrow(analysis_data),
    " 条观测。"
  )
  
  # 检查是否还有足够的数据
  if (nrow(analysis_data) == 0) {
    stop(outcome, "删除缺失值后没有可分析的数据。")
  }
  
  # 至少需要两个时间点
  if (nlevels(analysis_data$Time) < 2) {
    stop(outcome, "只有一个有效时间点，无法比较时间效应。")
  }
  
  # 至少需要两个受试者
  if (nlevels(analysis_data$ID) < 2) {
    stop(outcome, "有效数据中少于两个受试者。")
  }
  
  # 统计每名受试者的有效测量次数
  id_counts <- table(analysis_data$ID)
  
  # 至少应有部分受试者接受过重复测量
  if (!any(id_counts >= 2)) {
    stop(
      outcome,
      "中每名受试者都只有一次有效测量，",
      "不适合使用ID随机截距模型。"
    )
  }
  
  
  # ----------------------------------------------------------
  # 7.2 建立线性混合效应模型
  # ----------------------------------------------------------
  
  # 动态生成模型公式
  # 例如：PSSS ~ Time + (1 | ID)
  model_formula <- as.formula(
    paste0(
      outcome,
      " ~ Time + (1 | ID)"
    )
  )
  
  # 建立线性混合效应模型
  fit <- lmerTest::lmer(
    formula = model_formula,
    data = analysis_data,
    REML = TRUE
  )
  
  # 检查模型是否出现奇异拟合
  if (lme4::isSingular(fit, tol = 1e-4)) {
    warning(
      outcome,
      "模型出现奇异拟合，",
      "这可能表示ID随机截距的方差接近0。",
      call. = FALSE
    )
  }
  
  
  # ----------------------------------------------------------
  # 7.3 检验Time的总体效应
  # ----------------------------------------------------------
  
  # 使用Satterthwaite方法计算自由度和P值
  anova_result <- anova(
    fit,
    ddf = "Satterthwaite"
  )
  
  # 把行名称转换为普通变量
  anova_df <- data.frame(
    effect = rownames(anova_result),
    as.data.frame(anova_result),
    row.names = NULL,
    check.names = FALSE
  )
  
  
  # ----------------------------------------------------------
  # 7.4 计算估计边际均值
  # ----------------------------------------------------------
  
  # 计算每个时间点的估计边际均值
  emm_grid <- emmeans(
    fit,
    specs = ~ Time
  )
  
  # 提取估计边际均值及其95%置信区间
  emm_ci <- as.data.frame(
    summary(
      emm_grid,
      infer = c(TRUE, FALSE),
      level = 0.95,
      adjust = "none"
    )
  )
  
  
  # ----------------------------------------------------------
  # 7.5 Tukey事后两两比较
  # ----------------------------------------------------------
  
  # 比较所有时间点组合
  pairwise_result <- contrast(
    emm_grid,
    method = "pairwise",
    adjust = "tukey"
  )
  
  # 转换为普通数据框
  pairwise_df <- as.data.frame(
    pairwise_result
  )
  
  
  # ----------------------------------------------------------
  # 7.6 生成显著性字母
  # ----------------------------------------------------------
  
  # 根据Tukey校正后的比较生成紧凑字母分组
  cld_result <- multcomp::cld(
    emm_grid,
    adjust = "tukey",
    Letters = letters,
    alpha = 0.05,
    sort = FALSE
  )
  
  # 转换为普通数据框
  cld_df <- as.data.frame(cld_result)
  
  # 删除字母前后的空格
  cld_df$.group <- trimws(cld_df$.group)
  
  # 只保留Time和显著性字母
  letter_df <- cld_df[, c("Time", ".group")]
  
  # 将95%置信区间与显著性字母合并
  plot_df <- left_join(
    emm_ci,
    letter_df,
    by = "Time"
  )
  
  
  # ----------------------------------------------------------
  # 7.7 设置图形名称
  # ----------------------------------------------------------
  
  # 获取当前结局变量的英文解释
  display_label <- unname(
    outcome_labels[[outcome]]
  )
  
  # 医学蓝色
  medical_blue <- "#2C7FB8"
  
  
  # ----------------------------------------------------------
  # 7.8 绘制折线图：估计均值 ± SE
  # ----------------------------------------------------------
  
  p_line <- ggplot(
    plot_df,
    aes(
      x = Time,
      y = emmean,
      group = 1
    )
  ) +
    
    # 连接各时间点的估计边际均值
    geom_line(
      color = medical_blue,
      linewidth = 1.1
    ) +
    
    # 添加估计边际均值点
    geom_point(
      color = medical_blue,
      size = 3
    ) +
    
    # 添加估计边际均值±1个标准误
    geom_errorbar(
      aes(
        ymin = emmean - SE,
        ymax = emmean + SE
      ),
      width = 0.1,
      color = "black"
    ) +
    
    # 在误差棒上方添加显著性字母
    geom_text(
      aes(
        y = emmean + SE,
        label = .group
      ),
      vjust = -1.1,
      size = 5,
      fontface = "bold"
    ) +
    
    # 设置标题和坐标轴名称
    labs(
      title = paste0(
        display_label,
        " across time"
      ),
      x = "Time",
      y = paste0(
        outcome,
        " estimated marginal mean (± SE)"
      )
    ) +
    
    # 设置白底主题
    theme_bw() +
    
    # 调整图形样式
    theme(
      plot.title = element_text(
        face = "bold",
        size = 14,
        hjust = 0.5
      ),
      axis.title = element_text(size = 13),
      axis.text = element_text(
        size = 11,
        color = "black"
      ),
      panel.grid.minor = element_blank(),
      panel.grid.major = element_line(
        color = "#E6E6E6"
      )
    ) +
    
    # 在纵轴上下留出空间
    scale_y_continuous(
      expand = expansion(
        mult = c(0.08, 0.18)
      )
    )
  
  
  # ----------------------------------------------------------
  # 7.9 绘制柱状图：估计均值 ± SE
  # ----------------------------------------------------------
  
  p_bar <- ggplot(
    plot_df,
    aes(
      x = Time,
      y = emmean,
      fill = Time
    )
  ) +
    
    # 直接按照emmean数值绘制柱子
    geom_col(
      width = 0.6,
      color = "black",
      alpha = 0.8
    ) +
    
    # 添加估计边际均值±1个标准误
    geom_errorbar(
      aes(
        ymin = emmean - SE,
        ymax = emmean + SE
      ),
      width = 0.2
    ) +
    
    # 在误差棒上方添加显著性字母
    geom_text(
      aes(
        y = emmean + SE,
        label = .group
      ),
      vjust = -0.8,
      size = 5,
      fontface = "bold"
    ) +
    
    # 设置标题和坐标轴名称
    labs(
      title = paste0(
        "Post-hoc test results for ",
        outcome
      ),
      x = "Time points",
      y = paste0(
        outcome,
        " estimated marginal mean (± SE)"
      )
    ) +
    
    # 使用经典主题
    theme_classic() +
    
    # 调整图形样式
    theme(
      legend.position = "none",
      plot.title = element_text(
        face = "bold",
        size = 14,
        hjust = 0.5
      ),
      axis.title = element_text(size = 13),
      axis.text = element_text(
        size = 11,
        color = "black"
      )
    ) +
    
    # 在纵轴顶部留出空间
    scale_y_continuous(
      expand = expansion(
        mult = c(0, 0.16)
      )
    )
  
  
  # ----------------------------------------------------------
  # 7.10 保存当前结局变量的结果
  # ----------------------------------------------------------
  
  # 保存模型摘要
  capture.output(
    summary(fit),
    file = file.path(
      output_dir,
      paste0(outcome, "_model_summary.txt")
    )
  )
  
  # 保存Time总体效应检验
  write.csv(
    anova_df,
    file = file.path(
      output_dir,
      paste0(outcome, "_ANOVA.csv")
    ),
    row.names = FALSE
  )
  
  # 保存Tukey两两比较结果
  write.csv(
    pairwise_df,
    file = file.path(
      output_dir,
      paste0(outcome, "_Tukey_pairwise.csv")
    ),
    row.names = FALSE
  )
  
  # 保存估计边际均值、95%CI和显著性字母
  write.csv(
    plot_df,
    file = file.path(
      output_dir,
      paste0(outcome, "_EMM_CLD.csv")
    ),
    row.names = FALSE
  )
  
  # 保存折线图
  ggsave(
    filename = file.path(
      output_dir,
      paste0(outcome, "_line_SE.png")
    ),
    plot = p_line,
    width = 8,
    height = 6,
    units = "in",
    dpi = 300,
    bg = "white"
  )
  
  # 保存柱状图
  ggsave(
    filename = file.path(
      output_dir,
      paste0(outcome, "_bar_SE.png")
    ),
    plot = p_bar,
    width = 8,
    height = 6,
    units = "in",
    dpi = 300,
    bg = "white"
  )
  
  
  # ----------------------------------------------------------
  # 7.11 在控制台显示当前结果
  # ----------------------------------------------------------
  
  cat(
    "\n\n========================================\n",
    "当前分析变量：", outcome, "\n",
    "========================================\n"
  )
  
  cat("\nTime总体效应检验：\n")
  print(anova_df)
  
  cat("\nTukey两两比较：\n")
  print(pairwise_df)
  
  cat("\n估计边际均值和显著性字母：\n")
  print(plot_df)
  
  # 在RStudio绘图窗口显示图片
  print(p_line)
  print(p_bar)
  
  
  # ----------------------------------------------------------
  # 7.12 返回当前分析的全部结果
  # ----------------------------------------------------------
  
  return(
    list(
      model = fit,
      anova = anova_df,
      pairwise = pairwise_df,
      emmeans = plot_df,
      line_plot = p_line,
      bar_plot = p_bar
    )
  )
}


# ============================================================
# 8. 依次分析六个结局变量
# ============================================================

# 创建空列表，用于保存所有模型结果
results <- vector(
  mode = "list",
  length = length(outcomes)
)

# 使用结局变量名称为列表命名
names(results) <- outcomes

# 依次运行六个模型
for (outcome in outcomes) {
  
  results[[outcome]] <- analyse_one_outcome(
    outcome = outcome,
    dat = dat,
    output_dir = output_dir
  )
}


# ============================================================
# 9. 合并六个结局变量的估计边际均值
# ============================================================

# 从每个模型结果中提取估计边际均值
emm_all <- bind_rows(
  lapply(
    outcomes,
    function(outcome) {
      
      current_df <- results[[outcome]]$emmeans
      
      # 添加结局变量名称
      current_df$outcome <- outcome
      
      # 添加用于分面图显示的完整名称
      current_df$outcome_label <- unname(
        outcome_labels[[outcome]]
      )
      
      return(current_df)
    }
  )
)

# 按照指定顺序排列六个分面
emm_all$outcome_label <- factor(
  emm_all$outcome_label,
  levels = unname(
    outcome_labels[outcomes]
  )
)


# ============================================================
# 10. 绘制六个结局变量的合并分面图
# ============================================================

# 设置统一颜色
npj_blue <- "#2C7FB8"

# 创建分面图
p_all <- ggplot(
  emm_all,
  aes(
    x = Time,
    y = emmean,
    group = 1
  )
) +
  
  # 添加95%置信区间阴影
  geom_ribbon(
    aes(
      ymin = lower.CL,
      ymax = upper.CL
    ),
    fill = npj_blue,
    alpha = 0.15
  ) +
  
  # 添加估计边际均值折线
  geom_line(
    color = npj_blue,
    linewidth = 1.05
  ) +
  
  # 添加估计边际均值点
  geom_point(
    color = npj_blue,
    size = 2.5
  ) +
  
  
  
  # 六个结局变量分别显示
  # scales = "free_y"允许每个指标使用自己的纵轴范围
  facet_wrap(
    ~ outcome_label,
    scales = "free_y",
    ncol = 2
  ) +
  
  # 设置坐标轴名称
  labs(
    title = NULL,
    x = "Time",
    y = "Estimated marginal mean (95% CI)"
  ) +
  
  # 使用白底主题
  theme_bw() +
  
  # 调整图形格式
  theme(
    strip.text = element_text(
      face = "bold",
      size = 11
    ),
    strip.background = element_rect(
      fill = "#F5F5F5",
      color = NA
    ),
    axis.title = element_text(size = 12),
    axis.text = element_text(
      size = 10,
      color = "black"
    ),
    panel.grid.minor = element_blank(),
    panel.grid.major = element_line(
      color = "#E6E6E6"
    )
  ) +
  
  # 在纵轴顶部增加空间，避免字母被裁切
  scale_y_continuous(
    expand = expansion(
      mult = c(0.08, 0.18)
    )
  )

# 显示合并分面图
print(p_all)

# 保存合并分面图
ggsave(
  filename = file.path(
    output_dir,
    "Fig_S1_EMM_trajectories.png"
  ),
  plot = p_all,
  width = 10,
  height = 12,
  units = "in",
  dpi = 600,
  bg = "white"
)

# 保存全部估计边际均值
write.csv(
  emm_all,
  file = file.path(
    output_dir,
    "All_outcomes_EMM.csv"
  ),
  row.names = FALSE
)


# ============================================================
# 11. 分析完成提示
# ============================================================

message(
  "全部分析完成。结果保存在：",
  output_dir
)

