# app.py —— Shiny 前端（UI + 调用），推理细节在 bp_infer.py
from shiny import App, ui, reactive, render
import numpy as np
from bp_infer import predict_proba

THRESHOLD = 0.5  # 如需对齐论文Specificity≈95%，可用阈值扫描后再改

app_ui = ui.page_sidebar(
    ui.sidebar(
        ui.h5("请输入 6 个特征："),
        ui.input_numeric("f1", "SLE.D1(Being punished)", 0.0),
        ui.input_numeric("f2", "SLE.D4(Learning pressure)", 0.0),
        ui.input_numeric("f3", "SLE.D5(Adaptation problem)", 0.0),
        ui.input_numeric("f4", "SS.D3(Utilisation of social support)", 0.0),
        ui.input_numeric("f5", "EI.D2(Appraisal and recognition of emotion in others)", 0.0),
        ui.input_numeric("f6", "EI.D3(Regulation of emotion in oneself)", 0.0),
        ui.input_action_button("calc", "计算", class_="btn-primary"),
        ui.hr(),
        ui.p("结果仅供科研参考。")
    ),
    ui.panel_title("BP神经网络风险计算器"),
    ui.card(ui.h4("结果"), ui.output_text("label"), ui.output_text("prob"), class_="mt-3")
)

def server(input, output, session):
    result = reactive.Value(None)

    @reactive.effect
    @reactive.event(input.calc)
    def _do_predict():
        x = np.array([
            input.f1(), input.f2(), input.f3(),
            input.f4(), input.f5(), input.f6()
        ], dtype=np.float32).reshape(1, -1)
        prob = float(predict_proba(x))
        label = "高风险" if prob >= THRESHOLD else "低风险"
        result.set((label, prob))

    @output 
    @render.text
    def label():
        r = result.get()
        return "点击“计算”查看判定。" if r is None else f"判定：{r[0]}"

    @output 
    @render.text
    def prob():
        r = result.get()
        return "" if r is None else f"概率：{r[1]:.4f}（阈值 {THRESHOLD:.2f}）"

app = App(app_ui, server)

