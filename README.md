# 혼란방지스튜디오 플레이테스트

히든워드와 단어영토전을 한 Codespace에서 실행해 친구와 새 규칙을 테스트할 수 있습니다. 단어영토전은 최고 유사도가 40%를 넘어야 빈칸을 점령하고, 85%를 넘어야 점령한 칸을 잠급니다.

1. [플레이테스트용 Codespace 열기](https://codespaces.new/choi4774/honranbangji-studio/tree/playtest?quickstart=1)에서 2코어 환경을 만들거나 기존 환경을 다시 엽니다.
2. 처음 한 번, 게임 배포 파일 `SeoulGames.tar.gz`를 왼쪽 파일 탐색기의 저장소 최상단으로 끌어 놓습니다.
3. 아래 터미널에서 `python3 start_games.py`를 실행합니다. 이전 버전의 공식 배포 파일도 새 규칙을 자동 적용합니다.
4. 두 서버의 준비 메시지가 나오면 **Ports** 탭에서 `8765`(히든워드)와 `8770`(단어영토전)을 각각 우클릭하고 **Port Visibility → Public**을 선택합니다. 표시된 게임 주소를 친구에게 공유합니다.
5. 테스트를 마치면 터미널에서 Ctrl+C를 누르고 [내 Codespaces](https://github.com/codespaces)에서 해당 환경의 **Stop codespace**를 선택합니다. 같은 환경에서 다시 테스트할 때는 파일 업로드 없이 3단계부터 진행합니다.

Codespace가 멈추면 접속도 멈춥니다. 실행 중인 방은 서버 메모리에 있고, 신고·건의 등 SQLite 기록은 같은 Codespace의 작업 폴더에 보관합니다. 이 저장소는 게임 엔진과 데이터 파일을 포함하지 않습니다.
