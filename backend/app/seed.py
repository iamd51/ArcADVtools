from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Chapter, Character, Location, NodeDocument, Project, ScriptBlock, StoryEdge, StoryNode, Variable, VariableEffect
from .resource_links import backfill_project_resource_links


PROJECT_ID = "project-yumachi"


def seed_database(session: Session) -> None:
    if session.scalar(select(Project).where(Project.id == PROJECT_ID)):
        if not session.scalar(select(Character).where(Character.project_id == PROJECT_ID)):
            session.add_all([
                Character(id="character-protagonist", project_id=PROJECT_ID, name="主角", role="主角", description="受邀前往幽町調查失蹤事件。", status="in_progress"),
                Character(id="character-landlord", project_id=PROJECT_ID, name="房東", role="重要配角", description="白雲庵的經營者，似乎知道失蹤案的內情。", status="in_progress"),
            ])
        if not session.scalar(select(Location).where(Location.project_id == PROJECT_ID)):
            session.add_all([
                Location(id="location-station", project_id=PROJECT_ID, name="幽町車站", region="幽町外圍", description="深夜只剩一盞燈的無人車站。", status="final"),
                Location(id="location-inn", project_id=PROJECT_ID, name="山間民宿「白雲庵」", region="幽町村內", description="村裡唯一的民宿。", status="in_progress"),
                Location(id="location-ruins", project_id=PROJECT_ID, name="祠堂遺跡", region="幽町山區", description="搜索隊最後留下痕跡的地方。", status="draft"),
            ])
        seed_variable_effects(session)
        session.flush()
        backfill_project_resource_links(session, PROJECT_ID)
        session.commit()
        return
    session.add(Project(id=PROJECT_ID, name="幽町奇譚", description="雨夜抵達山間小鎮，追查一間民宿隱藏的真相。"))
    session.flush()
    chapters = [
        Chapter(id="chapter-prologue", project_id=PROJECT_ID, title="序章", sort_order=0, status="final"),
        Chapter(id="chapter-1", project_id=PROJECT_ID, title="第一章　失蹤", sort_order=1, status="in_progress"),
        Chapter(id="chapter-2", project_id=PROJECT_ID, title="第二章　回音", sort_order=2, status="draft"),
        Chapter(id="chapter-ending", project_id=PROJECT_ID, title="結局", sort_order=3, status="draft"),
    ]
    session.add_all(chapters)
    session.flush()
    nodes = [
        StoryNode(id="node-sc001", chapter_id="chapter-1", readable_id="SC001", node_type="scene", title="車站", summary="深夜的無人車站。雨聲吞沒了末班車離去的聲音。", purpose="建立孤立感，讓玩家第一次看見幽町。", status="final", location="幽町車站", time="深夜", characters="主角", developer_notes="雨勢偏大，月台只留一盞燈。", cover_url="/assets/station.png", position_x=50, position_y=180),
        StoryNode(id="node-sc002", chapter_id="chapter-1", readable_id="SC002", node_type="scene", title="民宿", summary="主角抵達村裡唯一的民宿，發現行李早已被送來。", purpose="建立民宿的詭異氛圍，引出進山的選擇。", status="in_progress", location="山間民宿「白雲庵」", time="夜晚", characters="主角、房東", developer_notes="房東語氣親切但眼神奇怪。", cover_url="/assets/inn.png", position_x=290, position_y=160),
        StoryNode(id="node-ch001", chapter_id="chapter-1", readable_id="CH001", node_type="choice", title="是否進山", summary="要進山調查嗎？", purpose="讓玩家決定先探查線索或留在村內。", status="in_progress", location="民宿門前", time="夜晚", characters="主角、房東", developer_notes="選擇後設定 route_mountain。", position_x=540, position_y=220),
        StoryNode(id="node-sc010", chapter_id="chapter-1", readable_id="SC010", node_type="scene", title="進山調查", summary="往山路前進，調查失蹤地點。", purpose="取得舊神社與失蹤案的線索。", status="in_progress", location="舊參道", time="深夜", characters="主角", developer_notes="林間霧氣逐漸加重。", cover_url="/assets/ruins.png", position_x=790, position_y=60),
        StoryNode(id="node-sc011", chapter_id="chapter-1", readable_id="SC011", node_type="scene", title="留在村內", summary="留在村內打聽消息，察覺居民在隱瞞某件事。", purpose="提供房東與村史線索。", status="in_progress", location="幽町商店街", time="深夜", characters="主角、房東", developer_notes="沿用雨夜氣氛。", cover_url="/assets/inn.png", position_x=790, position_y=310),
        StoryNode(id="node-sc020", chapter_id="chapter-2", readable_id="SC020", node_type="scene", title="祠堂遺跡", summary="在祠堂遺跡前發現搜索隊留下的痕跡。", purpose="讓兩條支線重新匯合。", status="review", location="祠堂遺跡", time="破曉前", characters="主角、房東", developer_notes="切換低頻環境音。", cover_url="/assets/ruins.png", position_x=1050, position_y=185),
        StoryNode(id="node-if002", chapter_id="chapter-2", readable_id="IF002", node_type="condition", title="持有護身符", summary="條件：變數『護身符』為真", purpose="依玩家是否取得道具改變揭露內容。", status="draft", location="祠堂遺跡", time="破曉前", characters="主角", developer_notes="未定義變數警告示範。", condition_expression="護身符 == true", position_x=560, position_y=500),
        StoryNode(id="node-ed01", chapter_id="chapter-ending", readable_id="ED01", node_type="ending", title="真相", summary="揭開幽町與失蹤事件的真相。", purpose="完成真結局。", status="draft", location="祠堂遺跡", time="黎明", characters="主角、房東", developer_notes="片尾前保留五秒黑畫面。", position_x=1060, position_y=450),
    ]
    session.add_all(nodes)
    session.flush()
    edges = [
        ("e1", "node-sc001", "node-sc002", "", "normal", ""),
        ("e2", "node-sc002", "node-ch001", "", "normal", ""),
        ("e3", "node-ch001", "node-sc010", "是", "choice", "route_mountain == true"),
        ("e4", "node-ch001", "node-sc011", "否", "choice", "route_mountain == false"),
        ("e5", "node-sc010", "node-sc020", "", "normal", ""),
        ("e6", "node-sc011", "node-sc020", "", "normal", ""),
        ("e7", "node-sc002", "node-if002", "", "condition", "investigated_inn == true"),
        ("e8", "node-if002", "node-sc020", "", "condition", "護身符 == true"),
        ("e9", "node-sc020", "node-ed01", "", "normal", ""),
    ]
    session.add_all([StoryEdge(id=i, source_node_id=s, target_node_id=t, label=l, edge_type=k, condition_expression=c) for i, s, t, l, k, c in edges])
    session.add_all([
        Variable(id="var-route", project_id=PROJECT_ID, name="route_mountain", data_type="boolean", initial_value="false", description="是否選擇進山。"),
        Variable(id="var-investigated", project_id=PROJECT_ID, name="investigated_inn", data_type="boolean", initial_value="false", description="是否調查過民宿。"),
    ])
    seed_variable_effects(session)
    doc_text = "主角推開房門。行李箱已經放在床邊。\n\n主角：「我的行李怎麼會在這裡？」\n\n房東：「你昨天不是已經送過來了嗎？」"
    doc_json = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "主角推開房門。行李箱已經放在床邊。"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "主角：「我的行李怎麼會在這裡？」"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "房東：「你昨天不是已經送過來了嗎？」"}]},
    ]}
    session.add(NodeDocument(node_id="node-sc002", tiptap_json=json.dumps(doc_json, ensure_ascii=False), plain_text=doc_text))
    rows = [
        ("sb1", 1, "ACT", "主角", "推開房門。行李箱已經放在床邊。", "", "民宿房間_夜", "門開聲", ""),
        ("sb2", 2, "TALK", "主角", "我的行李怎麼會在這裡？", "困惑", "民宿房間_夜", "", ""),
        ("sb3", 3, "TALK", "房東", "你昨天不是已經送過來了嗎？", "微笑", "民宿房間_夜", "", "語氣平靜"),
        ("sb4", 4, "TALK", "主角", "可是……我不記得有人幫我拿啊。", "遲疑", "民宿房間_夜", "", ""),
        ("sb5", 5, "NARRATION", "", "房東微微一笑，表情難以捉摸。", "", "民宿房間_夜", "環境音", ""),
    ]
    session.add_all([ScriptBlock(id=i, node_id="node-sc002", sort_order=o, block_type=t, speaker=s, text=x, expression=e, background=b, sound=se, notes=n) for i, o, t, s, x, e, b, se, n in rows])
    backfill_project_resource_links(session, PROJECT_ID)
    session.commit()


def seed_variable_effects(session: Session) -> None:
    definitions = [
        ("effect-route-true", "node-sc010", "var-route", 1, "set", "true", "enter"),
        ("effect-route-false", "node-sc011", "var-route", 1, "set", "false", "enter"),
        ("effect-investigated", "node-sc011", "var-investigated", 2, "set", "true", "exit"),
    ]
    for effect_id, node_id, variable_id, sort_order, operation, value, timing in definitions:
        if not session.get(VariableEffect, effect_id):
            session.add(VariableEffect(
                id=effect_id, node_id=node_id, variable_id=variable_id, sort_order=sort_order,
                operation=operation, value=value, timing=timing,
            ))
