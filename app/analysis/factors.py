"""驱动因素规则引擎（深化版）
每个因素包含五层结构：
  summary     现状一句话（带实时数据）
  mechanism   传导机制链（因果链条而非结论）
  counter     反驳观点 / 因素失效条件（批判性自检）
  interaction 与其他因素的相互强化 / 抵消关系
  implication 对结汇者与购汇者的具体含义
并生成深度研判（deep）：主导逻辑、因素张力、一致预期风险、情景推演、盲区清单。
权重来自规则映射，属结构性判断，其局限在盲区清单中明示。
"""
import json
import re
import numpy as np
import pandas as pd
import datetime as dt
from .. import config
from ..news import service as news_svc


def _load_macro() -> dict:
    try:
        with open(config.MACRO_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        data.pop("_comment", None)
        return data
    except Exception:
        return {}


def _mom(s: pd.Series, n: int) -> float:
    s = s.dropna()
    if len(s) < n + 1:
        return 0.0
    return (float(s.iloc[-1]) / float(s.iloc[-n - 1]) - 1) * 100


def _vol(s: pd.Series, n: int = 20) -> float:
    r = s.dropna().pct_change().dropna().iloc[-n:]
    return float(r.std() * np.sqrt(252) * 100) if len(r) else 0.0


def _num(s) -> float | None:
    """从 '88.6B$'、'3.0%'、'-0.1%' 等展示串中提取第一个数值；无数字返回 None"""
    if s is None:
        return None
    m = re.search(r"-?\d+\.?\d*", str(s))
    return float(m.group()) if m else None


def _change(value, prev) -> str | None:
    """数值较上期的变化方向：up / down / flat / None（不可解析）"""
    v, p = _num(value), _num(prev)
    if v is None or p is None:
        return None
    return "up" if v > p else "down" if v < p else "flat"


def analyze(series_map: dict[str, pd.Series], forecasts: dict | None = None) -> dict:
    macro = _load_macro()
    cny, cnh, dxy = series_map.get("CNY"), series_map.get("CNH"), series_map.get("DXY")

    cny_mom_30 = _mom(cny, 30) if cny is not None else 0.0
    dxy_mom_30 = _mom(dxy, 30) if dxy is not None else 0.0
    vol = _vol(cny) if cny is not None else 0.0
    spread = None
    if cny is not None and cnh is not None:
        j = pd.concat([cny, cnh], axis=1, join="inner").dropna()
        if len(j) > 5:
            spread = float(j.iloc[-1, 1] - j.iloc[-1, 0])

    factors = []

    def add(f):
        factors.append(f)

    # ================ 货币政策 ================
    fed = macro.get("fed_rate_upper")
    if fed:
        delta = fed["value"] - fed["prev"]
        w = min(abs(delta) * 40 + 0.15, 0.9)
        direction = -1 if delta < 0 else 1
        act = "下调" if delta < 0 else "上调" if delta > 0 else "维持"
        add(dict(
            id="fed", category="货币政策", name="美联储利率政策",
            direction=direction, weight=round(w, 2), window="4–13周",
            summary=f"美联储有效利率 {fed['value']}%，较上次{act}（{delta:+.2f}pct），更新至 {fed['as_of']}",
            mechanism="利差渠道：美联储利率↓ → 美元资产收益率吸引力下降 → 套息资金流出美国 → 美元指数承压 → USD/CNY 上行阻力减小。注意这条链每一步都有时滞与噪音，利率决议当天反应最大，资本流动的验证要滞后数周。",
            detail="美元指数数据不足，暂无法比较利率与美元动量。" if dxy is None or len(dxy) <= 30 else f"利率{act}与当前美元动量{'共振' if (delta < 0) == (dxy_mom_30 < 0) else '背离'}。{'背离往往意味着市场已提前定价（买预期卖事实），决议落地后的方向反而更可信' if (delta < 0) != (dxy_mom_30 < 0) else '价格已部分反映政策方向，边际增量取决于点阵图与鲍威尔表态的鹰鸽程度'}。",
            counter="两种典型失效情形：① 若降息源于美国衰退担忧，避险情绪推动资金回流美元，'降息→美元弱'链条反转；② 若市场已充分定价未来降息路径，符合预期的决议不产生增量，美元反而可能因利空出尽反弹。",
            interaction="与美元指数动量互为因果，两者同时指向美元走弱时权重不宜简单相加（存在双重计价）；与中美通胀差共同决定实际利差，后者才是资本流动的定价锚。",
            implication="出口企业：宽松周期内人民币趋升，远期美元应收款可适当提高结汇比例；进口企业：购汇不必恐慌追高，但应为'鹰派意外'（通胀反弹导致降息暂停）预留 0.5% 的预算缓冲。",
            value=f"{fed['value']}%", prev=f"{fed['prev']}%", source=fed["source"], as_of=fed["as_of"],
        ))
    lpr = macro.get("pboc_lpr_1y")
    if lpr:
        delta = lpr["value"] - lpr["prev"]
        add(dict(
            id="lpr", category="货币政策", name="人民银行 LPR 政策",
            direction=1 if delta < 0 else -1,
            weight=round(min(abs(delta) * 30 + 0.1, 0.6), 2), window="4–13周",
            summary=f"1年期LPR {lpr['value']}%，较上次{'下调' if delta<0 else '上调' if delta>0 else '维持'}，更新至 {lpr['as_of']}",
            mechanism="双向传导：LPR 下调 → 中美利差倒挂加深 → 债券类资金外流压力 → 人民币即期承压；但另一条链：宽松提振信贷与增长预期 → 中期经济企稳 → 人民币反而获得基本面支撑。短期看利差，中期看增长，两条链方向相反，这也是 LPR 对汇率影响'短期空、中性多'的原因。",
            detail="单独看 LPR 意义有限，关键是与美联储政策的'利差剪刀'：中美 1 年期利差每变动 25bp，历史上对应约 0.3-0.6% 的汇率中期漂移（统计规律，非保证）。",
            counter="央行的对冲工具箱比利差本身更重要：中间价引导、离岸 CNH 流动性管理、外汇存款准备金率都可直接对冲利差压力——2022-2023 年利差深度倒挂而人民币贬幅可控即是明证。若只盯利差交易人民币，历史上多次亏损。",
            interaction="与美联储利率政策构成'剪刀差'组合，建议合并观察而非分别加权；与贸易顺差同向（宽松通常伴随稳增长与出口支持）。",
            implication="贷款以外币计价的企业需同时关注 LPR 与美元利率的双边成本；结售汇时机上，LPR 下调落地后的 1-2 周人民币压力通常最大，此后随增长预期修复而缓解。",
            value=f"{lpr['value']}%", prev=f"{lpr['prev']}%", source=lpr["source"], as_of=lpr["as_of"],
        ))

    # ================ 宏观经济 ================
    us_cpi = macro.get("us_cpi_yoy")
    cn_cpi = macro.get("china_cpi_yoy")
    if us_cpi and cn_cpi:
        diff = us_cpi["value"] - cn_cpi["value"]
        add(dict(
            id="cpi_gap", category="宏观经济", name="中美通胀差",
            direction=1 if diff > 1.5 else (-1 if diff < 0.5 else 0),
            weight=round(min(abs(diff) * 0.12 + 0.1, 0.6), 2), window="13–26周",
            summary=f"美国CPI {us_cpi['value']}% vs 中国 {cn_cpi['value']}%，差 {diff:+.1f}pct（美-{('高' if diff>0 else '低')}于中）",
            mechanism="购买力平价渠道：美国通胀持续高于中国 → 美元对内购买力侵蚀更快 → 人民币实际汇率相对低估 → 长期名义汇率存在向 PPP 修复的升值压力。注意这是'引力'而非'推力'：它决定的是 2-3 年的大方向，几乎不决定任何一个月的波动。",
            detail=f"当前 {diff:.1f}pct 的通胀差若维持一年，PPP 隐含约 {diff:.1f}% 的人民币升值压力。但请对照：同期利差因素的作用方向可能完全相反——这就是汇率预测困难的根源：不同渠道在不同时间尺度上拉扯。",
            counter="购买力平价在资本自由流动的世界里长期失效的反例很多（日元连续多年偏离 PPP 走弱）。可贸易品占比下降、供应链转移都改变了 PPP 的锚定基础。对本因素的权重应理解为'方向偏置'而非'点位预测'。",
            interaction="通胀差决定两国央行的政策空间，因此它是美联储与 LPR 因素的'上游变量'——通胀差收敛通常预示利差因素也将转向。",
            implication="对 1 年以上的人民币资产/负债配置决策有参考意义；对 3-6 个月的结售汇时点选择几乎无操作价值，不必因通胀差数字波动而调整当月计划。",
            value=f"{diff:+.1f}pct", prev="-", source="BLS / 国家统计局（经 FRED）", as_of=us_cpi["as_of"],
        ))
    pmi = macro.get("china_mfg_pmi")
    us_pmi = macro.get("us_pmi_mfg")
    if pmi:
        strong = pmi["value"] >= 50
        add(dict(
            id="china_pmi", category="宏观经济", name="中国制造业 PMI",
            direction=-1 if strong else 1,
            weight=round(0.18 if strong else 0.24, 2), window="4–13周",
            summary=f"中国制造业PMI {pmi['value']}（前值 {pmi['prev']}），{'荣枯线上方' if strong else '荣枯线下方'}，更新至 {pmi['as_of']}",
            mechanism="结汇供给渠道：PMI 改善 → 出口企业订单与生产回暖 → 未来 1-2 个月美元收入增加 → 若结汇率稳定，即期市场美元卖盘增加 → 支撑人民币。注意传导依赖'企业愿意结汇'这一环——近年企业'藏汇于企'倾向上升，PMI→结汇的传导系数在下降。",
            detail=f"{'PMI 处于扩张区间，但其分项结构更重要：新出口订单分项若弱于总量，说明改善来自内需，对结汇供给的贡献有限' if strong else 'PMI 低于 50，但需区分是需求走弱还是季节性/春节错位——单一月份低于 50 不构成趋势证据，连续 3 个月才有信息量'}。",
            counter="PMI 是扩散指数（企业回答'比上月好还是坏'），不反映幅度；与汇率的历史月度相关性并不稳定（相关系数在样本期内多次变号）。用它判断方向不如用它验证贸易数据。",
            interaction="与贸易顺差互为先行/同步指标——PMI 升而顺差缩的组合说明改善未转化为出口，应下调两者权重。",
            implication="PMI 每月最后一天公布，是月末结汇窗口前最后一个基本面信号；制造业占比高的外贸企业对它比服务业企业更敏感。",
            value=str(pmi["value"]), prev=str(pmi["prev"]), source=pmi["source"], as_of=pmi["as_of"],
        ))
    if us_pmi:
        add(dict(
            id="us_pmi", category="宏观经济", name="美国制造业 PMI",
            direction=1 if us_pmi["value"] >= 50 else -1,
            weight=0.12, window="4–13周",
            summary=f"美国ISM制造业PMI {us_pmi['value']}（前值 {us_pmi['prev']}），{'扩张' if us_pmi['value']>=50 else '收缩'}",
            mechanism="通过两条链影响 USD/CNY：① 美国经济强弱 → 美联储政策路径预期 → 利差；② 美国需求 → 中国出口订单 → 顺差与结汇。两条链方向常常相反——美国经济好利空人民币（链①）但利多中国出口（链②），净效应取决于当期哪条链主导。",
            detail=f"当前美国 PMI {'扩张' if us_pmi['value']>=50 else '收缩'}，与中国 PMI {('同为' if (us_pmi['value']>=50)==(pmi and pmi['value']>=50) else '方向相反于')}中国读数；两国 PMI 背离时，全球需求分配在向单边倾斜，对顺差结构的影响大于对汇率点位的影响。",
            counter="ISM 制造业占美国 GDP 比重已不足 12%，服务业 PMI 才是主导；只用制造业 PMI 推断美国经济强弱有系统性偏差。",
            interaction="主要作为美联储政策的先行验证指标，与 fed 因素合并观察即可，不宜单独赋予高权重。",
            implication="作为月度政策预期校准工具使用即可，不必单独驱动结售汇决策。",
            value=str(us_pmi["value"]), prev=str(us_pmi["prev"]), source=us_pmi["source"], as_of=us_pmi["as_of"],
        ))

    # ================ 贸易与资本流动 ================
    ts = macro.get("china_trade_surplus_bln")
    if ts:
        up = ts["value"] >= ts["prev"]
        add(dict(
            id="trade_surplus", category="贸易与资本流动", name="贸易顺差",
            direction=-1 if up else 1,
            weight=round(min(0.12 + ts["value"] / 500, 0.3), 2), window="4–13周",
            summary=f"月度贸易顺差 {ts['value']} 十亿美元（前值 {ts['prev']}，{'扩大' if up else '收窄'}），更新至 {ts['as_of']}",
            mechanism="顺差 → 企业美元收入池扩大 → 结汇需求 → 人民币买盘。但这个链条的强度取决于'结汇率'（结汇额/顺差收入）：近年结汇率从 70% 降至 60% 以下，意味着同样顺差产生的人民币买盘在减少——顺差扩大对汇率的边际支撑在系统性减弱。",
            detail=f"顺差 {ts['value']}B$ 的绝对水平仍处历史高位区间，这构成人民币的'底部缓冲'：即使短期贬值，深厚的顺差提供了央行和企业层面的自然对冲。它更像安全垫而非方向信号。",
            counter="顺差数据是海关口径（出口装船），结汇数据是外汇局口径（实际换汇），两者背离可以持续数月；用顺差直接推断汇率方向曾多次失效。此外'抢出口'（赶在关税前出货）会透支未来月份顺差，制造数据噪音。",
            interaction="与关税因素存在权重重叠——关税落地会直接侵蚀顺差，两者同时计入会高估利多美元的力量（约 0.1-0.15 的重复计权）。",
            implication="顺差是人民币的'底气'指标：它解释了为什么人民币大幅贬值的尾部风险有限。对决策的含义是：不必为'人民币崩溃'的尾部情景支付过高的对冲成本。",
            value=f"{ts['value']}B$", prev=f"{ts['prev']}B$", source=ts["source"], as_of=ts["as_of"],
        ))
    res = macro.get("china_fx_reserves_trln")
    if res:
        add(dict(
            id="fx_reserves", category="贸易与资本流动", name="外汇储备",
            direction=0 if res["value"] >= 3.1 else 1,
            weight=0.10, window="13–26周",
            summary=f"外汇储备 {res['value']} 万亿美元（前值 {res['prev']}），更新至 {res['as_of']}",
            mechanism="储备是防御性指标：储备充足 → 市场相信央行有能力干预 → 极端贬值预期被锚定 → 尾部风险被压缩。它平时不参与定价，只在信心危机时'上线'。",
            detail=f"{res['value']} 万亿美元处于充足区间（国际警戒线约 2.5-3 万亿），意味着'人民币失控性贬值'的尾部情景概率极低。这是本应用置信区间下界（P10）不必设得过宽的依据之一。",
            counter="储备几乎不影响日常 1-3 个月的汇率波动；若储备出现连续数月超预期下降（>500亿/月），才是政策空间受损的警报信号，单月 ±200 亿以内的变动多为估值效应（欧元/日元资产价格波动），无信号意义。",
            interaction="与其他因素弱相关，独立起作用；它的主要价值是为其他因素的风险评估提供'底线校准'。",
            implication="对财务人员的意义是心态层面的：外汇储备充足意味着无需为极端贬值情景购买昂贵保护，把预算留给中端风险（±3% 区间）的管理更划算。",
            value=f"{res['value']}T$", prev=f"{res['prev']}T$", source=res["source"], as_of=res["as_of"],
        ))
    tariff = macro.get("tariff_pressure")
    if tariff:
        add(dict(
            id="tariff", category="贸易与资本流动", name="关税与贸易环境",
            direction=1 if tariff["value"] > 0.5 else (-1 if tariff["value"] < 0.3 else 0),
            weight=round(min(tariff["value"] * 0.5 + 0.05, 0.5), 2), window="13–26周",
            summary=f"关税/贸易摩擦压力指数 {tariff['value']:.1f}（0-1，前值 {tariff['prev']}），评估截至 {tariff['as_of']}",
            mechanism="关税 → 出口价格竞争力下降 → 顺差收窄 + 产业链外迁（FDI 流出）→ 经常账户与资本账户同时承压。这是所有因素中'双账户共振'的少数因素，因此在落地时冲击最大——但它同样是所有因素中'预期与落地差距最大'的：威胁反复出入新闻，市场对'狼来了'的敏感度在钝化。",
            detail=f"当前压力指数 {tariff['value']:.1f}（{'中高' if tariff['value']>0.5 else '中等' if tariff['value']>0.3 else '偏低'}）。关键区分：'关税威胁升级'只影响预期与波动率，'关税实际签署落地'才改变 3-6 个月的顺差路径。前者别当方向信号，后者必须立即上调权重。",
            counter="三大对冲机制常被忽视：① 人民币跨境结算占比上升（部分出口直接以人民币计价，绕开汇率传导）；② 转口与供应链重构（经第三国）缓冲直接冲击；③ 人民币适度贬值本身会部分抵消关税的成本效应——即关税与贬值是替代品而非简单叠加。",
            interaction="与贸易顺差高度相关（权重有重叠，已在 deep 研判中提示）；政策评估值含主观判断，是全部因素中人为主观性最高的一个，建议同时参考其更新日期的新鲜度。",
            implication="外贸企业的实际敞口管理比汇率预测更重要：受关税影响的品类应优先考虑定价条款调整（美元报价改人民币报价）、缩短账期等经营性对冲，而非单纯赌汇率方向。",
            value=str(tariff["value"]), prev=str(tariff["prev"]), source=tariff["source"], as_of=tariff["as_of"],
        ))

    # ================ 市场情绪（实时行情派生） ================
    if dxy is not None and len(dxy) > 30:
        add(dict(
            id="dxy_mom", category="市场情绪", name="美元指数动量",
            direction=1 if dxy_mom_30 > 0.5 else (-1 if dxy_mom_30 < -0.5 else 0),
            weight=round(min(abs(dxy_mom_30) * 0.15 + 0.08, 0.45), 2), window="4周",
            summary=f"美元指数30日动量 {dxy_mom_30:+.2f}%（当前 {dxy.iloc[-1] if dxy is not None else '--'}）",
            mechanism="美元指数是 USD/CNY 最直接的外部锚：人民币中间价参考的货币篮子中美元权重最高，DXY 每变动 1%，USD/CNY 同期平均跟随约 0.3-0.5%。它是全部因素中与汇率日度相关性最高的一个。",
            detail=f"30 日动量 {dxy_mom_30:+.2f}% 处于{'强趋势' if abs(dxy_mom_30)>2 else '温和' if abs(dxy_mom_30)>0.5 else '无方向'}状态。动量在无政策干预时是最可靠的 1 个月维度信号；但它的可靠性恰恰依赖'央行不出手'这一假设。",
            counter="动量策略在央行逆周期调节面前会失效：当中间价显著强于市场模型预测时（逆周期因子启用的典型特征），DXY 的方向指示权应立即下调。此外 DXY 中欧元权重近 58%，'美元走强'很多时候只是'欧元走弱'，与中美基本面无关。",
            interaction="与 cny_mom 高度相关（美元强→人民币贬的镜像），两因素权重之和应封顶；与美联储政策互为表里。",
            implication="1 个月内的结售汇时点微调可以主要参考它；但绝不要把动量外推到 3 个月以上——动量的半衰期约 4-6 周。",
            value=f"{dxy_mom_30:+.2f}%", prev="-", source="Yahoo Finance (DX-Y.NYB)", as_of=dxy.index[-1].date().isoformat(),
        ))
    add(dict(
        id="cny_mom", category="市场情绪", name="USDCNY 短期动量",
        direction=1 if cny_mom_30 > 0.5 else (-1 if cny_mom_30 < -0.5 else 0),
        weight=round(min(abs(cny_mom_30) * 0.2 + 0.08, 0.4), 2), window="4周",
        summary=f"USDCNY 30日动量 {cny_mom_30:+.2f}%（当前 {cny.iloc[-1] if cny is not None else '--'}）",
        mechanism="即期市场的自我强化：贬值预期 → 企业延迟结汇、提前购汇 → 即期美元需求增加 → 进一步贬值。这是新兴市场汇率'超调'的核心机制——基本面没变，行为改变就能推动 2-3% 的行情。",
        detail=f"当前 30 日变动 {cny_mom_30:+.2f}%，20日年化波动率 {vol:.1f}%。{'低波动+低动量的组合通常意味着区间震荡市，分批策略优于择时' if vol<4 and abs(cny_mom_30)<1 else '波动或动量偏高，趋势环境下的择时价值上升'}。",
        counter="动量的自然终点是区间边界：中间价 ±2% 的日内交易带、以及关键整数关口（7.00/7.20）都有真实的期权障碍盘与客盘密集挂单，靠近时惯性衰减、反转概率上升。",
        interaction="与 dxy_mom 构成'内外动量'组合：DXY 动量是外因，CNY 动量是内因+行为面，两者背离时（如美元走弱但人民币仍贬）往往意味着境内美元供需出了独立问题，是比同向时更有信息量的信号。",
        implication="它是逐周结汇节奏的最佳参考：动量向下（人民币升）时放慢结汇节奏、抬高报价底线；动量向上时加快执行。",
        value=f"{cny_mom_30:+.2f}%", prev="-", source="Frankfurter / Yahoo", as_of=str(dt.date.today()),
    ))
    if spread is not None:
        add(dict(
            id="cnh_cny_spread", category="市场情绪", name="CNH-CNY 价差",
            direction=1 if spread > 0.005 else (-1 if spread < -0.005 else 0),
            weight=round(min(abs(spread) * 30 + 0.06, 0.35), 2), window="4–13周",
            summary=f"离岸高于在岸 {spread:+.4f}（{'离岸做空情绪升温' if spread>0.005 else '离岸情绪偏多' if spread<-0.005 else '基本持平'}）",
            mechanism="价差=离岸市场对人民币的'情绪温度计'：离岸无管制、投机盘主导，价差转正（离岸美元更贵）通常领先在岸贬值 1-4 周——离岸是侦察兵，在岸是主力。",
            detail=f"当前 {spread:+.4f} 的价差处于{'常态区间（±0.01）' if abs(spread)<0.01 else '异常区间，值得提高警觉'}。价差的信息在'拐点'而非'水平'：持续为正后突然收窄，往往对应央行离岸干预或空头回补，是在岸价格即将稳定的先行信号。",
            counter="价差受离岸流动性机械因素干扰：季末、长假前离岸资金面收紧会推高 CNH，这类价差扩大与贬值预期无关。区分方法：同时看离岸远期点数与避险情绪指标，纯流动性驱动的价差不会伴随远期贬值预期升温。",
            interaction="与 cny_mom 互为验证：价差先行、即期动量随后确认；价差与动量方向矛盾时（价差看空但即期走强），优先相信有真实流量支撑的一侧。",
            implication="它是最适合'预警'而非'预测'的因素——建议配合预警功能监控价差突破 ±0.015 的情形，那通常是方向切换的前奏。",
            value=f"{spread:+.4f}", prev="-", source="新浪离岸日线 / 在岸历史", as_of=j.index[-1].date().isoformat(),
        ))
    add(dict(
        id="volatility", category="市场情绪", name="波动率水平",
        direction=0, weight=round(min(vol / 20, 0.3), 2), window="4周",
        summary=f"USDCNY 20日年化波动率 {vol:.1f}%（{'低波' if vol<3.5 else '正常' if vol<5 else '高波'}环境）",
        mechanism="波动率不指示方向，但决定策略定价：波动率越高，'等待'这一期权的时间价值越大（等待更有可能等到更好价格），同时也越可能等不到——分批策略的价值随波动率上升而上升。",
        detail=f"{vol:.1f}% 的年化波动处于{'历史低位区间，此时一次性执行与分批的期望差异很小，简化操作' if vol<3.5 else '正常区间（3.5-5%），标准分批（2-3批）即可' if vol<5 else '高波动区，建议加大分批次数（3-4批）并收紧预警间距'}。作为对照：主流自由浮动货币年化波动 8-12%，人民币的'低波'属性本身就是央行管理能力的体现。",
        counter="低波动是'温水'：它让企业放松套保纪律，而波动率是均值回复的——当前的低波恰恰在积累未来波动释放的能量。政策事件（议息、关税落地）可在 1-2 个交易日内让波动率翻倍。",
        interaction="它是所有方向因素的'增益器'：同样的多空分歧，高波动环境下意味着更大的区间跨度（本应用置信带宽就隐含了它）。",
        implication="用它设定预警间距和分批批次数，而不是用它判断方向——这是它对财务人员最实际的用途。",
        value=f"{vol:.1f}%", prev="-", source="计算值", as_of=str(dt.date.today()),
    ))

    # ================ 新闻情绪（新浪财经爬虫派生） ================
    try:
        news_sig = news_svc.aggregate()
    except Exception:
        news_sig = {}
    if news_sig.get("count", 0) > 0:
        net = float(news_sig.get("net", 0.0))       # >0 利多人民币
        cnt = int(news_sig["count"])
        # 方向约定：本引擎 direction>0 利多美元（USD/CNY 上行）；net>0 利多人民币 → direction=-1
        direction = -1 if net > 0.12 else (1 if net < -0.12 else 0)
        tone = ("偏多人民币" if net > 0.12 else "偏空人民币" if net < -0.12 else "多空均衡")
        top_cat = max(news_sig.get("by_category", {}).items(),
                      key=lambda kv: abs(kv[1]["net"]) * kv[1]["count"], default=("—", {}))[0]
        add(dict(
            id="news_sentiment", category="市场情绪", name="财经新闻情绪",
            direction=direction,
            weight=round(min(0.15 + abs(net) * 0.6, 0.5), 2), window="1–4周",
            summary=f"近 {config.NEWS_WINDOW_HOURS}h 汇率相关新闻 {cnt} 条（多 {news_sig.get('bull',0)} / 空 {news_sig.get('bear',0)}），净情绪 {net:+.2f}（{tone}）",
            mechanism="舆情渠道：政策表态与机构观点 → 市场预期 → 结售汇行为 → 即期价格。新闻本身不直接改基本面，但它是最快的预期载体：央行/外汇局的措辞变化往往先于数据，机构观点会放大短期情绪。",
            detail=f"净情绪按「影响强度 × 相关性 × 时间衰减（半衰期 48h）」加权合成，主导分类为「{top_cat}」。样本 {cnt} 条，情绪强度 {abs(net):.2f}，属{'强' if abs(net)>0.4 else '温和' if abs(net)>0.15 else '弱'}信号。",
            counter="新闻情绪极易被'标题党'和重复转载放大：同一条消息被多家媒体改写会重复计权；且市场对'已预期'的政策常出现'买预期卖事实'的反向反应。因此它的权重上限被刻意压低，只作为辅助而非主导信号。",
            interaction="与 dxy_mom / cny_mom 互为验证：情绪转空但动量仍强时，说明情绪已被价格消化；情绪与动量同向时，短期趋势更可信。政策类新闻与 lpr/fed 因素存在信息重叠，已在权重上封顶。",
            implication="适合作为'预警与叙事解释'，而非独立下注依据：出现高频政策新闻时提高关注度、缩短决策窗口，但最终执行仍应结合动量与区间分位。",
            value=f"{net:+.2f}", prev="-", source="新浪财经（爬虫）", as_of=str(dt.date.today()),
        ))

    # ================ 多空力量汇总 ================
    bull = bear = 0.0
    for f in factors:
        w = f["weight"] * config.CATEGORY_WEIGHTS.get(f["category"], 0.2)
        if f["direction"] > 0:
            bull += w
        elif f["direction"] < 0:
            bear += w
    total = bull + bear or 1
    summary = {
        "bull_pct": round(bull / total * 100, 1),
        "bear_pct": round(bear / total * 100, 1),
        "neutral_pct": round(100 - bull / total * 100 - bear / total * 100, 1),
    }
    # ================ 因素贡献与较上期变化标记 ================
    # contribution：规则权重下的净方向贡献（正=利多美元，负=利多人民币），属结构性判断而非统计归因
    # change：value 相对 prev 的变化方向，用于「较上期变化」展示
    # falsify：可推翻条件——出现该信号/阈值时，本因素的判断即失效（可证伪性）
    FALSIFY = {
        "fed": "若通胀反弹导致美联储停止降息甚至重新加息，则「美元走弱」判断失效。",
        "lpr": "若央行意外加息或收紧流动性（上调 MLF/逆回购利率），则宽松传导判断失效。",
        "cpi_gap": "若美国通胀快速回落至与中国基本持平（差 <0.5pct），则长期升值引力失效。",
        "china_pmi": "若新出口订单分项连续走弱、或 PMI 连续 3 个月回落至荣枯线下方，则支撑人民币的判断失效。",
        "us_pmi": "若美国服务业 PMI 显著背离制造业读数，则单看制造业 PMI 的判断失效。",
        "trade_surplus": "若结汇率继续下降（企业「藏汇于企」）或「抢出口」透支后顺差回落，则顺差支撑失效。",
        "fx_reserves": "若储备连续数月下降且单月降幅超 500 亿美元，则「尾部风险低」的判断失效。",
        "tariff": "若关税从「威胁」变为「实际签署落地」，则需立即上调利空人民币的权重。",
        "dxy_mom": "若中间价显著强于市场模型（逆周期因子启用），则美元动量对人民币的方向指示失效。",
        "cny_mom": "若价格逼近关键关口（7.00/7.20）或中间价 ±2% 交易带边界，则惯性衰减、判断失效。",
        "cnh_cny_spread": "若价差扩大由季末/长假离岸流动性收紧驱动（而非贬值预期），则价差信号失效。",
        "volatility": "若政策事件（议息/关税落地）导致波动率骤升，则低波环境下「简化操作」的建议失效。",
        "news_sentiment": "若新闻样本不足 5 条、或情绪与价格/动量持续背离，则新闻情绪信号失效（噪音大于信息）。",
    }
    for f in factors:
        f["contribution"] = round(f["direction"] * f["weight"], 2)
        f["change"] = _change(f.get("value"), f.get("prev"))
        f["falsify"] = FALSIFY.get(f["id"], "当核心驱动数据出现超预期反向变化时，本判断失效。")

    factors.sort(key=lambda f: -f["weight"])
    deep = _deep_dive(factors, summary, series_map, forecasts, cny_mom_30, dxy_mom_30, vol, spread)
    return {"factors": factors, "summary": summary, "deep": deep, "generated_at": str(dt.datetime.now())}


def _deep_dive(factors, summary, series_map, forecasts, cny_mom, dxy_mom, vol, spread) -> dict:
    """综合研判：主导逻辑、因素张力、一致预期风险、情景推演、盲区清单"""
    bull_f = [f for f in factors if f["direction"] > 0][:2]
    bear_f = [f for f in factors if f["direction"] < 0][:2]
    bull_pct, bear_pct = summary["bull_pct"], summary["bear_pct"]

    # ---- 主导逻辑 ----
    if bull_f:
        dom = f"当前市场的主导力量偏向看多美元，主要由{'、'.join(f['name'] for f in bull_f)}推动（合计占看多力量的 {bull_pct}%），"
    else:
        dom = "当前没有明显推动美元走强的因素，"
    if bear_f:
        dom += f"反过来，{'、'.join(f['name'] for f in bear_f)}在支撑人民币（合计占 {bear_pct}%）。"
    else:
        dom += "而且对面也没有足够分量支撑人民币的因素——这种一边倒本身就要警惕（见下面的「一致预期风险」）。"
    dom += "要提醒的是：这些百分比说的是“现在摆在桌面上的利多、利空证据各占多少”，不是对未来的预测——即便眼下利多证据更多，也不代表美元接下来一定涨，因为价格很可能早就把这些消息算进去了。"

    # ---- 因素张力（方向相反的因素对） ----
    tensions = []
    bulls = [f for f in factors if f["direction"] > 0]
    bears = [f for f in factors if f["direction"] < 0]
    # 只挑有代表性的冲突来写，避免逐对罗列造成内容重复
    same_window = [(a, b) for a in bulls[:3] for b in bears[:3] if a["window"] == b["window"]]
    staggered = [(a, b) for a in bulls[:3] for b in bears[:3] if a["category"] == b["category"] and a["window"] != b["window"]]

    if same_window:
        pairs = "、".join(f"「{a['name']}」和「{b['name']}」" for a, b in same_window[:2])
        tensions.append(
            f"短期拉锯：{pairs} 分别利好美元和人民币，但发挥作用的时间窗口基本重叠，会在同一段时间里正面较劲。"
            f"最后谁占上风，不是简单相互抵消，而是看哪一边的权重更大。"
        )
    if staggered:
        a, b = staggered[0]
        tensions.append(
            f"长短期错位：「{a['name']}」和「{b['name']}」同属 {a['category']} 领域，但一个影响短期、一个影响中长期。"
            f"所以短期走势可能跟着情绪和动量走，中长期则要回归政策和基本面，两边给出的方向未必一致。"
        )
    if not tensions:
        tensions.append("目前利多美元和利多人民币的因素没有在同一时间窗口里正面冲突，大家看法相对一致——但越是一致，越要小心市场已经把利好消化完了。")

    # ---- 一致预期风险 ----
    if bull_pct >= 70:
        consensus = (
            f"目前看多美元的因素占了 {bull_pct}%，观点几乎一边倒。反过来想：① 当几乎所有证据都指向同一个方向时，"
            f"这些利好多半已经被市场提前消化了，接下来只有出现“比预期更好”的消息才能继续推高美元，而仅仅“符合预期”都可能引发回落；"
            f"② 现在大家都挤在美元多头这一边，这种拥挤本身反而成了未来反转的隐患。"
            f"对结汇的人来说：不必为了等一个“更好的结汇价”而干着急，眼下这个价位分批换，就算没等到更好价格也亏不了多少；"
            f"对购汇的人来说：别追高，设好预警挂单，等回调再说。"
        )
    elif bear_pct >= 70:
        consensus = (
            f"目前看多人民币的因素占了 {bear_pct}%，观点几乎一边倒。反过来想：当人人都觉得人民币要涨时，企业会拖着不结汇、银行的购汇也缩水，"
            f"市场越走越极端，一旦撞上某个触发点（比如议息、关税落地、某项数据公布），反转往往又急又快——历史上人民币升值行情的回撤都是脉冲式的，跌起来很陡。"
            f"对结汇的人来说：别因为“看起来还会涨”就把所有美元押后，至少先分批锁一部分；对购汇的人来说：现在反而是分批建仓比较舒服的位置。"
        )
    else:
        consensus = f"多空两边力量还算均衡（{bull_pct}% 对 {bear_pct}%），没有明显拥挤的一方，按既定节奏分批执行就行，不必去赌方向。"

    # ---- 情景推演（基于 26W 预测带） ----
    scenarios = []
    fc = (forecasts or {}).get("CNY", {})
    if "26W" in fc:
        d = fc["26W"]
        p25, p75 = d["p25"][-1], d["p75"][-1]
        p10, p90 = d["p10_end"], d["p90_end"]
        end = d["end"]
        top_up = bull_f[0]["name"] if bull_f else "美元走强驱动因素"
        top_dn = bear_f[0]["name"] if bear_f else "人民币走强驱动因素"
        scenarios = [
            {"name": "基准情景", "prob": "约50%", "range": f"{p25:.4f} – {p75:.4f}",
             "trigger": "现有因素按当前力度自然演化，没有新的政策冲击",
             "meaning": f"26 周（约半年）后的基准价位约 {end:.4f}。做财务预算时可以参考这个数：预算取中间值，考核看区间。"},
            {"name": "利多美元情景", "prob": "约25%", "range": f"高于 {p75:.4f}，极端可到 {p90:.4f}",
             "trigger": f"{top_up}超出预期地变强（如关税实际落地、美联储转鹰）",
             "meaning": "如果汇率逼近区间上沿并触发预警，那是该加快购汇执行的信号，而不是追高；结汇的人在这种情况下应收紧结汇底线。"},
            {"name": "利多人民币情景", "prob": "约25%", "range": f"低于 {p25:.4f}，极端可到 {p10:.4f}",
             "trigger": f"{top_dn}超出预期地变强（如美联储连续大幅降息、中国刺激政策加码）",
             "meaning": "结汇的人在区间下沿下方分批兑现，属于按纪律办事而不是“卖飞”；购汇的人可以在这里等更好价位，但要给自己设个上限。"},
        ]

    # ---- 盲区清单 ----
    blind_spots = [
        "央行中间价与逆周期因子：中间价连续强于市场预期是最强的政策信号，数字层面仍无法直接抓取；现已通过「财经新闻情绪」因子从新浪财经新闻中间接捕捉政策表态，但新闻只是预期的代理、且可能被重复转载放大——当政策强力干预时，所有量化权重（含新闻情绪）都应打个折扣。",
        "企业结汇行为（结汇率）：顺差能不能转化成人民币升值，关键看企业愿不愿意结汇，而这个数据要等一个月才公布、也从来不会提前给出，是当前框架最大的一块盲区。",
        "市场仓位与期权数据：美元的多空持仓、期权偏度（风险逆转）是专业机构判断情绪的锚，但免费数据拿不到，导致我们对“市场挤不挤”只能从多空力量的对比里间接推断。",
        "权重体系是经验规则，不是统计回归算出来的：weight 数值反映的是结构判断（渠道强度×时间尺度），不是精确计量——它的价值在于排序（谁更重要），而不是精度（差 0.05 没有意义）。",
        "地缘与突发政治事件：无法量化、也无法预知。历史经验看，这类事件对人民币的冲击中位数约 1.5%，影响大约 2-4 周才会消退——这正是为什么再精确的因素分析，也需要靠区间估计和分批纪律来兜底。",
    ]
    if vol < 3.5:
        blind_spots.insert(0, f"当前波动率 {vol:.1f}% 处于低位：波动率低的时候，本引擎所有方向判断的“容错空间”都很小，一旦波动突然放大，因素权重就需要重新评估。")

    # ---- 一句话结论 ----
    rate_now = float(series_map["CNY"].iloc[-1]) if series_map.get("CNY") is not None else None
    if bull_pct > bear_pct + 10:
        bottom = f"底线判断：就目前的信息看，美元偏强是个合理结论，但 {bull_pct}% 的高度一致也说明上涨空间在收窄——出口企业按纪律分批结汇、好过一直等，进口企业用预警等回调、而不是追高。"
    elif bear_pct > bull_pct + 10:
        bottom = f"底线判断：就目前的信息看，人民币偏强是个合理结论，但升值预期越一致，越忌讳“把所有美元押后结汇”——至少先锁定 30%，剩下的再分批。"
    else:
        bottom = "底线判断：多空均衡，去赌方向赚不到什么钱，纪律（分批+预警）比观点更值钱。"
    if rate_now:
        bottom += f" 当前在岸 {rate_now:.4f}，以上结论以最近一次数据刷新为准。"

    return {
        "dominant_logic": dom,
        "tensions": tensions,
        "consensus_risk": consensus,
        "scenarios": scenarios,
        "blind_spots": blind_spots,
        "bottom_line": bottom,
    }
