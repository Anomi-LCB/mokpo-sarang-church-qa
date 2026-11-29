; 목포사랑의교회 행정Q&A — 공식 Windows 설치 마법사 (Inno Setup 6)

#ifndef ProjectRoot
  #define ProjectRoot "..\.."
#endif
#ifndef SeedDir
  #define SeedDir "..\..\build\installer_seed"
#endif
#ifndef HasKoreanIsl
  #define HasKoreanIsl "1"
#endif

[Setup]
AppId={{8D6E4921-7C31-4F92-9A0E-C81D2B4F9102}
AppName=목포사랑의교회 행정Q&A
AppVersion=4.6.1
AppVerName=목포사랑의교회 행정Q&A 4.6.1
AppPublisher=목포사랑의교회 행정·법규 검색 시스템
DefaultDirName={localappdata}\Programs\목포사랑의교회 행정Q&A
DefaultGroupName=목포사랑의교회 행정Q&A
DisableProgramGroupPage=yes
OutputDir={#ProjectRoot}\dist
OutputBaseFilename=목포사랑의교회 행정Q&A 설치
SetupIconFile={#ProjectRoot}\packaging\windows\app_icon.ico
UninstallDisplayIcon={app}\목포사랑의교회 행정Q&A.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=yes

[Languages]
#if HasKoreanIsl == "1"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 만들기"; GroupDescription: "추가 작업:"
Name: "startup"; Description: "Windows 시작 시 백그라운드 자동 실행 (교회 서버 PC용 · 개인 PC는 미체크 권장, 앱 내 [연결]에서 언제든 변경 가능)"; GroupDescription: "추가 작업:"; Flags: unchecked

[Dirs]
Name: "{app}\data"
Name: "{app}\data\downloads"
Name: "{app}\data\notebooks"
Name: "{app}\data\exports"
Name: "{app}\data\backups"
Name: "{app}\data\updates"
Name: "{app}\data\models"
Name: "{app}\data\packs"

[Files]
Source: "{#ProjectRoot}\dist\목포사랑의교회 행정Q&A\목포사랑의교회 행정Q&A.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\dist\목포사랑의교회 행정Q&A\사용안내.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\dist\목포사랑의교회 행정Q&A\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

; Branded Hybrid Offline Android APK (served automatically from [연결] modal)
Source: "{#ProjectRoot}\dist\목포사랑의교회-행정Q&A.apk"; DestDir: "{app}\data\downloads"; Flags: ignoreversion

; Clean empty SQLite schema DB (preserves existing user DB on upgrade; zero church PDFs baked into installer)
Source: "{#SeedDir}\church_search.db"; DestDir: "{app}\data"; Flags: onlyifdoesntexist

[Icons]
Name: "{group}\목포사랑의교회 행정Q&A"; Filename: "{app}\목포사랑의교회 행정Q&A.exe"; AppUserModelID: "MokpoSarangChurch.AdminQA"
Name: "{group}\사용 안내"; Filename: "{app}\사용안내.txt"
Name: "{group}\목포사랑의교회 행정Q&A 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\목포사랑의교회 행정Q&A"; Filename: "{app}\목포사랑의교회 행정Q&A.exe"; AppUserModelID: "MokpoSarangChurch.AdminQA"; Tasks: desktopicon
Name: "{userstartup}\목포사랑의교회 행정Q&A"; Filename: "{app}\목포사랑의교회 행정Q&A.exe"; Parameters: "--headless"; AppUserModelID: "MokpoSarangChurch.AdminQA"; Tasks: startup

[Run]
Filename: "{app}\목포사랑의교회 행정Q&A.exe"; Description: "목포사랑의교회 행정Q&A 지금 실행"; Flags: nowait postinstall skipifsilent

[Code]
var
  PdfSelectPage: TInputOptionWizardPage;
  PdfCodePage: TInputQueryWizardPage;
  AiModePage: TInputOptionWizardPage;
  ApiProviderPage: TInputOptionWizardPage;
  ApiKeyPage: TInputQueryWizardPage;

function HasAnySelectedPdf: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 0 to 3 do
  begin
    if PdfSelectPage.Values[I] then
    begin
      Result := True;
      Exit;
    end;
  end;
end;

function PackIdForIndex(Index: Integer): String;
begin
  case Index of
    0: Result := 'a1';
    1: Result := 'a2';
    2: Result := 'a3';
    3: Result := 'a4';
  else
    Result := 'a1';
  end;
end;

procedure KillRunningApp;
var
  ResultCode: Integer;
begin
  // Terminate any hidden tray/background instance BEFORE writing binaries or DB files
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "목포사랑의교회 행정Q&A.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(800);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  KillRunningApp;
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  KillRunningApp;
  Result := True;
end;

function JsonEscape(const S: String): String;
var
  R: String;
begin
  R := S;
  StringChangeEx(R, '\', '\\', True);
  StringChangeEx(R, '"', '\"', True);
  StringChangeEx(R, #13, '', True);
  StringChangeEx(R, #10, '', True);
  Result := R;
end;

procedure InitializeWizard;
begin
  // Step 1: Optional multi-select PDF pack checklist (ALL unchecked by default = clean empty library option)
  PdfSelectPage := CreateInputOptionPage(
    wpWelcome,
    'PDF 자료 선택 설치 (코드 잠금 서버 다운로드 · 선택 사항)',
    '설치 직후 서버에서 내려받을 PDF 자료를 선택해 주세요. 선택하지 않으면 빈 라이브러리로 설치됩니다.',
    '• 각 PDF 자료는 전용 코드(a1- ~ a4-)로 암호화되어 서버에 보관됩니다.' + #13#10 +
    '• 원하는 PDF만 체크한 뒤 다음 화면에서 코드를 입력하면 첫 실행 시 자동으로 내려받아 설치됩니다.' + #13#10 +
    '• 아무것도 체크하지 않고 [다음]을 누르면 빈 라이브러리로 설치되며, 앱 안의 [자료 라이브러리 → 서버 자료 코드 다운로드]에서 언제든 코드를 입력해 받을 수 있습니다.',
    False,
    False
  );
  PdfSelectPage.Add('a1 — 대한예수교장로회 총회헌법 (2000) · 344쪽');
  PdfSelectPage.Add('a2 — 목포사랑의교회 정관 · 26쪽');
  PdfSelectPage.Add('a3 — 2025년 사랑의교회 시행세칙 (서식 포함) · 228쪽');
  PdfSelectPage.Add('a4 — 총회헌법해설서 (2012 · 서식 포함) · 321쪽');
  PdfSelectPage.Values[0] := False;
  PdfSelectPage.Values[1] := False;
  PdfSelectPage.Values[2] := False;
  PdfSelectPage.Values[3] := False;

  // Step 2: Code input page (automatically skipped when 0 PDFs are checked!)
  PdfCodePage := CreateInputQueryPage(
    PdfSelectPage.ID,
    '선택한 PDF 자료 다운로드 코드 입력',
    '체크하신 각 PDF의 전용 다운로드 코드를 입력해 주세요.',
    '각 자료는 고유 코드(예: a1-교회이름-문서명)를 입력해야 복호화됩니다. 미선택 항목은 비활성화됩니다.'
  );
  PdfCodePage.Add('a1 총회헌법 코드 (a1-...):', False);
  PdfCodePage.Add('a2 목포사랑의교회 정관 코드 (a2-...):', False);
  PdfCodePage.Add('a3 시행세칙 코드 (a3-...):', False);
  PdfCodePage.Add('a4 총회헌법해설서 코드 (a4-...):', False);

  AiModePage := CreateInputOptionPage(
    wpSelectTasks,
    'AI 연결 방식 선택 (선택 사항)',
    '설치 후 사용할 AI 엔진 연결 방식을 선택하세요.',
    '지금 설정하지 않아도 앱 안의 [설정 → 화면 · AI 엔진]에서 언제든 CLI 또는 API로 자유롭게 변경할 수 있으며, 미연결 시에도 100% 오프라인 원문 검색이 동작합니다.',
    True,
    False
  );
  AiModePage.Add('자동 전환 / 나중에 앱에서 설정 (권장 — CLI 자동 감지 · 오프라인 즉시 사용)');
  AiModePage.Add('구독 CLI 연결 (Claude Code / Codex / Gemini CLI)');
  AiModePage.Add('API 키 직접 연결 (Anthropic · OpenAI · Gemini · 로컬 Ollama)');
  AiModePage.SelectedValueIndex := 0;

  ApiProviderPage := CreateInputOptionPage(
    AiModePage.ID,
    'API 공급자 선택',
    '사용할 AI API 서비스를 선택하세요.',
    '선택한 공급자의 API 키는 첫 실행 시 Windows DPAPI로 이 PC에만 로컬 암호화 저장됩니다.',
    True,
    False
  );
  ApiProviderPage.Add('Google Gemini API — 무료 티어 추천 (카드 불필요 · gemini-2.5-flash)');
  ApiProviderPage.Add('로컬 무료 AI Ollama (평생 0원 · 완전 오프라인 · gemma3:4b)');
  ApiProviderPage.Add('Anthropic Claude API (claude-sonnet-4-5)');
  ApiProviderPage.Add('OpenAI API (gpt-4.1-mini)');
  ApiProviderPage.SelectedValueIndex := 0;

  ApiKeyPage := CreateInputQueryPage(
    ApiProviderPage.ID,
    'API 키 및 세부 설정 (선택)',
    'API 키를 지금 입력하거나 비워 두고 나중에 앱 설정에서 입력할 수 있습니다.',
    '입력된 키는 첫 실행 직후 Windows 암호화 저장소로 이관되며 임시 설정 파일은 자동 삭제됩니다.'
  );
  ApiKeyPage.Add('API 키 (로컬 Ollama는 비워도 됨):', True);
  ApiKeyPage.Add('모델명 (선택 — 비우면 권장 기본 모델 사용):', False);
  ApiKeyPage.Add('커스텀 Base URL (선택 — Ollama 예: http://localhost:11434/v1):', False);
end;

procedure CurPageChanged(CurPageID: Integer);
var
  I: Integer;
begin
  if CurPageID = PdfCodePage.ID then
  begin
    for I := 0 to 3 do
    begin
      PdfCodePage.Edits[I].Enabled := PdfSelectPage.Values[I];
      PdfCodePage.PromptLabels[I].Enabled := PdfSelectPage.Values[I];
      if not PdfSelectPage.Values[I] then
        PdfCodePage.Values[I] := '';
    end;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  I: Integer;
  CodeVal: String;
begin
  Result := True;
  if CurPageID = PdfCodePage.ID then
  begin
    for I := 0 to 3 do
    begin
      if PdfSelectPage.Values[I] then
      begin
        CodeVal := Trim(PdfCodePage.Values[I]);
        if Length(CodeVal) < 4 then
        begin
          MsgBox(
            '선택하신 ' + PackIdForIndex(I) + ' PDF 자료의 다운로드 코드를 입력해 주세요.' + #13#10 +
            '(예: ' + PackIdForIndex(I) + '-교회이름-문서명)',
            mbError,
            MB_OK
          );
          WizardForm.ActiveControl := PdfCodePage.Edits[I];
          Result := False;
          Exit;
        end;
      end;
    end;
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = PdfCodePage.ID then
  begin
    Result := not HasAnySelectedPdf;
  end
  else if (PageID = ApiProviderPage.ID) or (PageID = ApiKeyPage.ID) then
  begin
    Result := (AiModePage.SelectedValueIndex <> 2);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  I: Integer;
  ModeStr, ApiProvStr, ApiKeyStr, ApiModelStr, ApiBaseStr: String;
  ItemsJson, PendingJson, JsonText, OutPath: String;
  Utf8Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    // 1) Save selected code-locked PDF download queue as UTF-8 JSON for first-launch automatic download
    OutPath := ExpandConstant('{app}\data\pending_pdf_packs.json');
    if HasAnySelectedPdf then
    begin
      ItemsJson := '';
      for I := 0 to 3 do
      begin
        if PdfSelectPage.Values[I] and (Trim(PdfCodePage.Values[I]) <> '') then
        begin
          if ItemsJson <> '' then
            ItemsJson := ItemsJson + ',' + #13#10;
          ItemsJson := ItemsJson +
            '    {"pack_id": "' + PackIdForIndex(I) + '", "code": "' + JsonEscape(Trim(PdfCodePage.Values[I])) + '"}';
        end;
      end;
      PendingJson := '{' + #13#10 +
        '  "catalog_url": "",' + #13#10 +
        '  "items": [' + #13#10 +
        ItemsJson + #13#10 +
        '  ]' + #13#10 +
        '}';
      SetArrayLength(Utf8Lines, 1);
      Utf8Lines[0] := PendingJson;
      SaveStringsToUTF8File(OutPath, Utf8Lines, False);
    end
    else
    begin
      if FileExists(OutPath) then
        DeleteFile(OutPath);
    end;

    // 2) Optional initial AI provider configuration
    if AiModePage.SelectedValueIndex = 1 then
      ModeStr := 'cli'
    else if AiModePage.SelectedValueIndex = 2 then
      ModeStr := 'api'
    else
      ModeStr := 'auto';

    if ModeStr <> 'auto' then
    begin
      case ApiProviderPage.SelectedValueIndex of
        0: ApiProvStr := 'gemini_api';
        1: ApiProvStr := 'openai_compatible';
        2: ApiProvStr := 'anthropic';
        3: ApiProvStr := 'openai';
      else
        ApiProvStr := 'gemini_api';
      end;

      ApiKeyStr := Trim(ApiKeyPage.Values[0]);
      ApiModelStr := Trim(ApiKeyPage.Values[1]);
      ApiBaseStr := Trim(ApiKeyPage.Values[2]);

      JsonText := '{' + #13#10 +
        '  "ai_connection_mode": "' + JsonEscape(ModeStr) + '",' + #13#10 +
        '  "ai_api_provider": "' + JsonEscape(ApiProvStr) + '",' + #13#10 +
        '  "ai_api_key": "' + JsonEscape(ApiKeyStr) + '",' + #13#10 +
        '  "ai_api_model": "' + JsonEscape(ApiModelStr) + '",' + #13#10 +
        '  "ai_api_base_url": "' + JsonEscape(ApiBaseStr) + '"' + #13#10 +
        '}';

      OutPath := ExpandConstant('{app}\data\initial_ai_config.json');
      SetArrayLength(Utf8Lines, 1);
      Utf8Lines[0] := JsonText;
      SaveStringsToUTF8File(OutPath, Utf8Lines, False);
    end;
  end;
end;
