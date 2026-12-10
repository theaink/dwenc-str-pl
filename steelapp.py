"""Streamlit Community Cloud 기존 진입점(steelapp.py) 호환 실행기.

기존 배포 설정(Main file path: steelapp.py)을 변경하지 않고도
통합 플랫폼(app.py)이 매 리런(rerun)마다 정상 실행되도록 연결합니다.
"""

from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
