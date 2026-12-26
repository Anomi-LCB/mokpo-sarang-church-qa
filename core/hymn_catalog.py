from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote_plus

# Verified 21st-Century New Hymnal (21세기 새찬송가) metadata index.
# Copyright-safe: stores ONLY official number, title, theological/pastoral themes, mood, and service timing (NO lyrics).
NEW_HYMNAL_CATALOG: list[dict[str, Any]] = [
    {"kind": "hymnal", "number": "8", "title": "거룩 거룩 거룩 전능하신 주님", "themes": ["예배", "거룩", "삼위일체", "경배", "하나님"], "mood": "장엄·경배", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "9", "title": "하늘에 가득찬 영광의 하나님", "themes": ["예배", "영광", "찬양", "창조"], "mood": "웅장·찬양", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "21", "title": "다 찬양하여라", "themes": ["찬양", "감사", "기쁨", "예배"], "mood": "기쁨·경배", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "28", "title": "복의 근원 강림하사", "themes": ["은혜", "감사", "축복", "구원", "예배"], "mood": "은혜·경배", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "31", "title": "찬양하라 복되신 구세주 예수", "themes": ["예수", "찬양", "구원", "기쁨"], "mood": "밝음·찬양", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "64", "title": "기뻐하며 경배하세", "themes": ["기쁨", "경배", "창조", "감사", "공동체"], "mood": "밝음·경배", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "79", "title": "주 하나님 지으신 모든 세계", "themes": ["창조", "섭리", "하나님", "경외", "구원"], "mood": "웅장·경외", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "85", "title": "구주를 생각만 해도", "themes": ["예수", "사랑", "묵상", "소망", "친밀함"], "mood": "잔잔·묵상", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "88", "title": "내 진정 사모하는", "themes": ["예수", "동행", "위로", "사랑", "친구"], "mood": "따뜻·고백", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "94", "title": "주 예수보다 더 귀한 것은 없네", "themes": ["예수", "가치관", "헌신", "세상", "우선순위", "제자도"], "mood": "깊은 고백", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "96", "title": "예수님은 누구신가", "themes": ["예수", "복음", "치유", "구원", "새가족"], "mood": "따뜻·복음", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "144", "title": "예수 나를 위하여", "themes": ["십자가", "고난", "보혈", "사랑", "속죄"], "mood": "엄숙·묵상", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "150", "title": "갈보리산 위에", "themes": ["십자가", "구속", "희생", "사랑", "복음"], "mood": "엄숙·감격", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "151", "title": "만왕의 왕 내 주께서", "themes": ["십자가", "은혜", "속죄", "헌신", "감사"], "mood": "감격·결단", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "182", "title": "강물 같이 흐르는 기쁨", "themes": ["성령", "기쁨", "충만", "평안"], "mood": "밝음·성령", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "183", "title": "빈 들에 마른 풀 같이", "themes": ["성령", "은혜", "부흥", "회복", "기도"], "mood": "간구·부흥", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "184", "title": "불길 같은 주 성령", "themes": ["성령", "능력", "부흥", "사역", "열정"], "mood": "뜨거움·결단", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "190", "title": "성령이여 강림하사", "themes": ["성령", "임재", "인도", "변화", "기도"], "mood": "간구·경건", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "191", "title": "내가 매일 기쁘게", "themes": ["성령", "동행", "기쁨", "순례", "천국"], "mood": "기쁨·확신", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "200", "title": "달고 오묘한 그 말씀", "themes": ["성경", "말씀", "진리", "생명", "큐티", "묵상"], "mood": "경건·기쁨", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "204", "title": "주의 말씀 듣고서", "themes": ["말씀", "순종", "반석", "실천", "제자도", "기초"], "mood": "확신·순종", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "210", "title": "시온성과 같은 교회", "themes": ["교회", "공동체", "하나님나라", "반석", "사명", "질서", "규정"], "mood": "웅장·확신", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "212", "title": "겸손히 주를 섬길 때", "themes": ["섬김", "겸손", "봉사", "제자", "사랑", "직분", "행정"], "mood": "겸손·헌신", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "213", "title": "나의 생명 드리니", "themes": ["헌신", "청지기", "시간", "재물", "순종", "삶", "재정"], "mood": "헌신·고백", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "220", "title": "사랑하는 주님 앞에", "themes": ["사랑", "연합", "공동체", "교제", "셀", "소그룹"], "mood": "따뜻·교제", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "250", "title": "구주의 십자가 보혈로", "themes": ["보혈", "회개", "용서", "구원", "십자가"], "mood": "감격·회개", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "252", "title": "나의 죄를 씻기는", "themes": ["보혈", "죄사함", "복음", "구원", "칭의"], "mood": "확신·복음", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "268", "title": "죄에서 자유를 얻게 함은", "themes": ["자유", "보혈", "승리", "복음", "능력"], "mood": "활기·승리", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "288", "title": "예수를 나의 구주 삼고", "themes": ["구원", "확신", "성령", "간증", "새가족"], "mood": "기쁨·확신", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "292", "title": "주 없이 살 수 없네", "themes": ["의지", "겸손", "은혜", "구원", "동행"], "mood": "절실·고백", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "301", "title": "지금까지 지내온 것", "themes": ["은혜", "감사", "인도", "섭리", "인생"], "mood": "감사·고백", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "304", "title": "그 크신 하나님의 사랑", "themes": ["사랑", "하나님", "은혜", "구원", "감격"], "mood": "장엄·은혜", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "305", "title": "나 같은 죄인 살리신", "themes": ["은혜", "구원", "회개", "새생명", "감사"], "mood": "깊은 은혜", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "310", "title": "아 하나님의 은혜로", "themes": ["은혜", "믿음", "확신", "구원", "신뢰"], "mood": "확신·감사", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "314", "title": "내 구주 예수를 더욱 사랑", "themes": ["사랑", "성화", "열망", "헌신", "고난"], "mood": "진지·사랑", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "321", "title": "날 대속하신 예수께", "themes": ["헌신", "사명", "제자도", "충성", "삶"], "mood": "결단·헌신", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "323", "title": "부름 받아 나선 이 몸", "themes": ["소명", "사명", "헌신", "선교", "직분", "순종"], "mood": "결연·헌신", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "325", "title": "예수가 함께 계시니", "themes": ["동행", "승리", "시험", "평안", "확신"], "mood": "밝음·확신", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "336", "title": "환난과 핍박 중에도", "themes": ["믿음", "인내", "고난", "충성", "교회"], "mood": "결연·믿음", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "337", "title": "내 모든 시험 무거운 짐을", "themes": ["기도", "위로", "고난", "짐", "예수"], "mood": "위로·기도", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "338", "title": "내 주를 가까이 하게 함은", "themes": ["친밀함", "고난", "동행", "기도", "영성"], "mood": "경건·묵상", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "348", "title": "마귀들과 싸울지라", "themes": ["영적전쟁", "승리", "믿음", "용기", "말씀"], "mood": "힘찬·승리", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "357", "title": "주 믿는 사람 일어나", "themes": ["믿음", "승리", "세상", "용기", "사명"], "mood": "힘찬·결단", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "364", "title": "내 기도하는 그 시간", "themes": ["기도", "위로", "친밀함", "영성", "훈련"], "mood": "잔잔·기도", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "369", "title": "죄짐 맡은 우리 구주", "themes": ["기도", "위로", "염려", "평안", "친구"], "mood": "따뜻·위로", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "370", "title": "주 안에 있는 나에게", "themes": ["평안", "위로", "찬양", "근심", "동행"], "mood": "평안·확신", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "384", "title": "나의 갈 길 다 가도록", "themes": ["인도", "섭리", "동행", "신뢰", "인생"], "mood": "신뢰·평안", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "393", "title": "오 신실하신 주", "themes": ["신실하심", "섭리", "은혜", "감사", "언약"], "mood": "깊은 신뢰", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "405", "title": "주의 친절한 팔에 안기세", "themes": ["안식", "평안", "신뢰", "위로", "동행"], "mood": "따뜻·안식", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "407", "title": "구주와 함께 나 죽었으니", "themes": ["연합", "십자가", "새생명", "성화", "믿음"], "mood": "확신·고백", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "412", "title": "내 영혼의 그윽히 깊은 데서", "themes": ["평안", "안식", "위로", "영성", "치유"], "mood": "평온·위로", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "413", "title": "내 평생에 가는 길", "themes": ["평안", "고난", "신뢰", "구원", "소망"], "mood": "장엄·위로", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "420", "title": "너 성결키 위해", "themes": ["거룩", "성화", "기도", "말씀", "제자훈련", "경건"], "mood": "경건·훈련", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "425", "title": "주님의 뜻을 이루소서", "themes": ["순종", "뜻", "성화", "겸손", "변화", "기도"], "mood": "겸손·기도", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "429", "title": "세상 모든 풍파 너를 흔들어", "themes": ["감사", "복", "위로", "승리", "일상"], "mood": "밝음·감사", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "430", "title": "주와 같이 길 가는 것", "themes": ["동행", "일상", "제자도", "순종", "기쁨"], "mood": "밝음·동행", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "435", "title": "나의 영원하신 기업", "themes": ["동행", "소망", "기업", "천국", "순례"], "mood": "따뜻·동행", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "438", "title": "내 영혼이 은총 입어", "themes": ["은혜", "하나님나라", "기쁨", "천국", "일상"], "mood": "기쁨·은혜", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "445", "title": "태산을 넘어 험곡에 가도", "themes": ["동행", "빛", "고난", "인도", "용기"], "mood": "힘찬·동행", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "449", "title": "예수 따라가며", "themes": ["순종", "신뢰", "제자도", "동행", "실천"], "mood": "밝음·순종", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "450", "title": "내 평생 소원 이것뿐", "themes": ["사명", "소원", "헌신", "복음", "인생"], "mood": "진지·헌신", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "453", "title": "예수 더 알기 원하네", "themes": ["예수", "성숙", "말씀", "배움", "양육", "제자훈련"], "mood": "열망·배움", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "455", "title": "주님의 마음을 본받는 자", "themes": ["성품", "예수닮기", "사랑", "섬김", "제자도", "인격"], "mood": "따뜻·성화", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "461", "title": "십자가를 질 수 있나", "themes": ["제자도", "십자가", "헌신", "결단", "충성"], "mood": "결연·결단", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "488", "title": "이 몸의 소망 무엔가", "themes": ["소망", "반석", "믿음", "칭의", "확신"], "mood": "단단·확신", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "491", "title": "저 높은 곳을 향하여", "themes": ["성장", "소망", "성숙", "천국", "비전"], "mood": "진취·소망", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "502", "title": "빛의 사자들이여", "themes": ["선교", "전도", "복음", "빛", "파송"], "mood": "힘찬·선교", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "505", "title": "온 세상 위하여", "themes": ["선교", "전도", "열방", "사랑", "복음"], "mood": "비전·선교", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "516", "title": "옳은 길 따르라 의의 길을", "themes": ["의", "윤리", "세상", "빛", "실천", "사명"], "mood": "힘찬·실천", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "540", "title": "주의 음성을 내가 들으니", "themes": ["순종", "부르심", "십자가", "친밀함", "결단"], "mood": "헌신·고백", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "542", "title": "구주 예수 의지함이", "themes": ["신뢰", "믿음", "의지", "확신", "평안"], "mood": "밝음·신뢰", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "545", "title": "이 눈에 아무 증거 아니 뵈어도", "themes": ["믿음", "인내", "약속", "확신", "고난"], "mood": "결연·믿음", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "546", "title": "주님 약속하신 말씀 위에서", "themes": ["약속", "말씀", "믿음", "확신", "승리"], "mood": "힘찬·확신", "timing": "파송 찬양"},
    {"kind": "hymnal", "number": "549", "title": "내 주여 뜻대로", "themes": ["순종", "뜻", "고난", "신뢰", "기도"], "mood": "경건·순종", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "559", "title": "사철에 봄바람 불어 잇고", "themes": ["가정", "부부", "가족", "신혼", "사랑", "화목"], "mood": "따뜻·가정", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "563", "title": "예수 사랑하심은", "themes": ["사랑", "어린이", "다음세대", "복음", "성경", "새가족"], "mood": "순수·따뜻", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "569", "title": "선한 목자 되신 우리 주", "themes": ["목자", "인도", "양육", "돌봄", "셀", "심방"], "mood": "따뜻·돌봄", "timing": "말씀 전 묵상"},
    {"kind": "hymnal", "number": "585", "title": "내 주는 강한 성이요", "themes": ["보호", "개혁", "진리", "승리", "하나님나라"], "mood": "장엄·승리", "timing": "여는 찬양"},
    {"kind": "hymnal", "number": "595", "title": "나 맡은 본분은", "themes": ["사명", "직분", "청지기", "충성", "책임", "리더십"], "mood": "진지·사명", "timing": "결단 찬양"},
    {"kind": "hymnal", "number": "620", "title": "여기에 모인 우리", "themes": ["공동체", "모임", "사랑", "교제", "셀", "소그룹", "축복"], "mood": "따뜻·환영", "timing": "여는 찬양"},
]

# Verified Korean Church CCM & Gospel Songs metadata index (NO lyrics, copyright-safe).
CCM_GOSPEL_CATALOG: list[dict[str, Any]] = [
    {"kind": "ccm", "number": "", "title": "은혜", "artist": "손경민", "themes": ["은혜", "감사", "일상", "인생", "고백", "구원"], "mood": "깊은 감사", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "행복", "artist": "손경민", "themes": ["행복", "기쁨", "일상", "동행", "새가족", "가정"], "mood": "따뜻·기쁨", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "하나님의 은혜", "artist": "신상우 / 조은아", "themes": ["은혜", "부르심", "감사", "사명", "동행"], "mood": "잔잔·감격", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "시선", "artist": "예수전도단 (김명선)", "themes": ["시선", "예배", "고난", "신뢰", "관점", "하나님나라"], "mood": "경배·집중", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "오직 예수뿐이네", "artist": "마커스워십", "themes": ["예수", "은혜", "고난", "신뢰", "복음", "우선순위"], "mood": "깊은 고백", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "예수 늘 함께 하시네", "artist": "마커스워십", "themes": ["동행", "일상", "위로", "신뢰", "평안"], "mood": "따뜻·확신", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "주 은혜임을", "artist": "마커스워십", "themes": ["은혜", "겸손", "감사", "사역", "헌신"], "mood": "고백·은혜", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "지금은 엘리야 때처럼", "artist": "마커스워십 / 어노인팅", "themes": ["부흥", "말씀", "기대", "열방", "승리"], "mood": "활기·선포", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "예배합니다", "artist": "어노인팅", "themes": ["예배", "임재", "경배", "마음", "헌신"], "mood": "경건·예배", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "온 땅의 주인", "artist": "어노인팅", "themes": ["창조", "구원", "정체성", "은혜", "경배"], "mood": "감격·경배", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "주님 마음 내게 주소서", "artist": "어노인팅", "themes": ["성품", "예수닮기", "사랑", "기도", "섬김", "영성"], "mood": "간구·성화", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "성령이 오셨네", "artist": "어노인팅 / 김도현", "themes": ["성령", "회복", "자유", "위로", "기쁨"], "mood": "따뜻·회복", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "꽃들도", "artist": "제이어스 (J-US)", "themes": ["창조", "고난", "소망", "찬양", "청년", "위로"], "mood": "서정·소망", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "내 모습 이대로", "artist": "제이어스 (J-US)", "themes": ["사랑", "수용", "치유", "새가족", "정체성", "청년"], "mood": "따뜻·치유", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "사랑은 여전히 사랑이어서", "artist": "제이어스 (J-US)", "themes": ["사랑", "복음", "관계", "공동체", "청년", "가정"], "mood": "서정·사랑", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "시편 139편", "artist": "제이어스 (J-US)", "themes": ["정체성", "인도", "하나님", "묵상", "말씀", "위로"], "mood": "깊은 묵상", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "광야를 지나며", "artist": "히즈윌 (HisWill)", "themes": ["광야", "고난", "훈련", "연단", "동행", "신뢰"], "mood": "깊은 위로", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "나는 예배자입니다", "artist": "어노인팅 / 위러브", "themes": ["예배", "삶", "일상", "정체성", "파송"], "mood": "결단·예배", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "시간을 뚫고", "artist": "위러브 (WELOVE)", "themes": ["사랑", "복음", "청년", "소망", "역사", "하나님나라"], "mood": "감격·청년", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "공감하시네", "artist": "위러브 (WELOVE)", "themes": ["위로", "치유", "공감", "고난", "청년", "소그룹"], "mood": "잔잔·위로", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "사명", "artist": "이권희 / 동방현주", "themes": ["사명", "헌신", "소명", "선교", "제자도", "리더십"], "mood": "결연·헌신", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "부흥", "artist": "고형원", "themes": ["부흥", "교회", "회복", "민족", "선교", "기도"], "mood": "웅장·기도", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "주님 다시 오실 때까지", "artist": "고형원", "themes": ["재림", "선교", "충성", "사명", "제자도", "인내"], "mood": "결연·파송", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "예수 닮기를", "artist": "옹기장이 / 어노인팅", "themes": ["예수닮기", "성품", "제자훈련", "성화", "겸손"], "mood": "경건·열망", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "주의 손에 나의 손을 포개고", "artist": "소리엘 / 김도훈", "themes": ["동행", "헌신", "기도", "신뢰", "섬김"], "mood": "따뜻·고백", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "약할 때 강함 되시네", "artist": "경배와찬양", "themes": ["능력", "겸손", "십자가", "회복", "신뢰"], "mood": "확신·찬양", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "주만 바라볼찌라", "artist": "경배와찬양", "themes": ["소망", "인내", "신뢰", "기도", "위로"], "mood": "잔잔·신뢰", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "목마른 사슴", "artist": "경배와찬양", "themes": ["갈망", "예배", "영성", "성령", "친밀함"], "mood": "경건·갈망", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "당신은 사랑받기 위해 태어난 사람", "artist": "이민섭", "themes": ["축복", "새가족", "사랑", "환영", "공동체", "소그룹"], "mood": "따뜻·축복", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "야곱의 축복", "artist": "소리엘", "themes": ["축복", "가정", "다음세대", "신혼", "공동체", "셀"], "mood": "따뜻·축복", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "주 품에 품으소서", "artist": "힐송 / 어노인팅", "themes": ["안식", "평안", "신뢰", "고난", "위로"], "mood": "깊은 평안", "timing": "말씀 전 묵상"},
    {"kind": "ccm", "number": "", "title": "나의 가장 낮은 마음", "artist": "박종호 / 어노인팅", "themes": ["겸손", "회개", "기도", "마음", "헌신"], "mood": "겸손·기도", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "선하신 목자", "artist": "어노인팅", "themes": ["목자", "인도", "양육", "평안", "신뢰"], "mood": "따뜻·신뢰", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "주가 일하시네", "artist": "김브라이언", "themes": ["신뢰", "일상", "믿음", "역사", "직장", "청년"], "mood": "밝음·확신", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "여호와께 돌아가자", "artist": "제이어스 (J-US)", "themes": ["회개", "회복", "사랑", "돌이킴", "부흥"], "mood": "간절·회복", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "그 사랑", "artist": "마커스워십", "themes": ["십자가", "사랑", "복음", "은혜", "구원"], "mood": "감격·복음", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "축복송 (하나님의 사랑을 사모하는 자)", "artist": "김수지", "themes": ["축복", "사랑", "새가족", "소그룹", "가정", "환영"], "mood": "따뜻·축복", "timing": "파송 찬양"},
    {"kind": "ccm", "number": "", "title": "주의 인자는 끝이 없고", "artist": "어노인팅", "themes": ["사랑", "신실하심", "감사", "예배", "은혜"], "mood": "기쁨·경배", "timing": "여는 찬양"},
    {"kind": "ccm", "number": "", "title": "하나님 아버지의 마음", "artist": "유효림", "themes": ["선교", "사랑", "이웃", "섬김", "복음", "목회"], "mood": "깊은 사랑", "timing": "결단 찬양"},
    {"kind": "ccm", "number": "", "title": "교회여 일어나라", "artist": "마커스워십", "themes": ["교회", "공동체", "부흥", "사명", "파송", "세상"], "mood": "힘찬·사명", "timing": "파송 찬양"},
]


def _norm(text: str) -> str:
    return re.sub(r"[^가-힣a-zA-Z0-9]+", "", (text or "").lower())


def build_song_links(item: dict[str, Any]) -> dict[str, str]:
    kind = item.get("kind", "ccm")
    num = str(item.get("number") or "").strip()
    title = str(item.get("title") or "").strip()
    artist = str(item.get("artist") or "").strip()
    if kind == "hymnal" and num:
        q_yt = f"새찬송가 {num}장 {title}"
        q_score = f"새찬송가 {num}장 {title} 악보"
    else:
        q_yt = f"{title} {artist} 찬양".strip()
        q_score = f"{title} {artist} 악보".strip()
    return {
        "youtube_search_url": f"https://www.youtube.com/results?search_query={quote_plus(q_yt)}",
        "sheet_search_url": f"https://www.google.com/search?q={quote_plus(q_score)}",
    }


def get_full_catalog(custom_hymns: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for h in custom_hymns or []:
        row = dict(h)
        row.setdefault("verified", True)
        row.setdefault("source", "교회 등록 애창곡")
        row.update(build_song_links(row))
        items.append(row)
    for h in NEW_HYMNAL_CATALOG:
        row = dict(h)
        row["artist"] = "21세기 새찬송가"
        row["verified"] = True
        row["source"] = "21세기 새찬송가 검증 인덱스"
        row.update(build_song_links(row))
        items.append(row)
    for c in CCM_GOSPEL_CATALOG:
        row = dict(c)
        row["verified"] = True
        row["source"] = "대표 CCM·복음송가 검증 인덱스"
        row.update(build_song_links(row))
        items.append(row)
    return items


def _audience_boost(item: dict[str, Any], audience: str) -> float:
    kind = item.get("kind", "")
    themes = set(item.get("themes") or [])
    boost = 0.0
    if item.get("source") == "교회 등록 애창곡":
        boost += 2.5
    if audience in ("adult_senior", "pastor_seminar"):
        if kind == "hymnal":
            boost += 1.5
    elif audience in ("youth_newlywed", "next_gen"):
        if kind == "ccm":
            boost += 1.5
        if audience == "youth_newlywed" and (themes & {"가정", "부부", "신혼", "청년", "사랑"}):
            boost += 2.0
    elif audience == "newcomer":
        if themes & {"새가족", "사랑", "축복", "환영", "복음", "은혜"}:
            boost += 2.0
    elif audience in ("discipleship", "cell_leader"):
        if themes & {"제자도", "제자훈련", "말씀", "순종", "섬김", "셀", "공동체", "사명"}:
            boost += 1.6
    return boost


def recommend_verified_hymns(
    query_text: str,
    audience: str = "discipleship",
    custom_hymns: list[dict[str, Any]] | None = None,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Deterministically recommend verified hymns (balanced New Hymnal + CCM) matching lecture content."""
    catalog = get_full_catalog(custom_hymns)
    q = (query_text or "").lower()
    scored: list[tuple[float, dict[str, Any]]] = []
    for item in catalog:
        score = _audience_boost(item, audience)
        matched_themes: list[str] = []
        for th in item.get("themes") or []:
            if th.lower() in q:
                score += 3.0
                matched_themes.append(th)
        title_words = [w for w in re.findall(r"[가-힣]{2,}", item.get("title", "")) if len(w) >= 2]
        for w in title_words:
            if w in q:
                score += 2.2
        if matched_themes:
            reason = f"강의 핵심 주제({', '.join(matched_themes[:3])})와 맞닿아 {item.get('timing', '찬양')} 시간에 적합합니다."
        else:
            reason = f"강의 분위기와 대상에 어울리는 검증된 {item.get('mood', '은혜')} 찬양입니다."
        enriched = dict(item)
        enriched["reason"] = reason
        enriched["matched_themes"] = matched_themes
        scored.append((score, enriched))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Pick a balanced mix: at least 1~2 New Hymnal + 1~2 CCM (plus custom if high-scoring)
    selected: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    hymnal_picks = [it for _, it in scored if it.get("kind") == "hymnal"]
    ccm_picks = [it for _, it in scored if it.get("kind") != "hymnal"]

    target_hymn = max(1, top_k // 2)
    for it in hymnal_picks:
        if len(selected) >= target_hymn:
            break
        k = _norm(f"{it.get('number')}{it.get('title')}")
        if k not in seen_keys:
            seen_keys.add(k)
            selected.append(it)

    for it in ccm_picks:
        if len(selected) >= top_k:
            break
        k = _norm(it.get("title", ""))
        if k not in seen_keys:
            seen_keys.add(k)
            selected.append(it)

    for _, it in scored:
        if len(selected) >= top_k:
            break
        k = _norm(f"{it.get('number')}{it.get('title')}")
        if k not in seen_keys:
            seen_keys.add(k)
            selected.append(it)

    # Assign clear progressive service timings if duplicated
    timings_order = ["여는 찬양", "말씀 전 묵상", "결단 찬양", "파송 찬양"]
    for idx, it in enumerate(selected):
        if not it.get("timing"):
            it["timing"] = timings_order[idx % len(timings_order)]
    return selected[:top_k]


def verify_and_enrich_hymn_recs(
    ai_recs: list[dict[str, Any]] | None,
    fallback_query: str,
    audience: str = "discipleship",
    custom_hymns: list[dict[str, Any]] | None = None,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Cross-verify AI hymn recommendations against the verified catalog to guarantee 0% wrong hymnal numbers."""
    catalog = get_full_catalog(custom_hymns)
    by_num = {str(it.get("number")).strip(): it for it in catalog if it.get("kind") == "hymnal" and it.get("number")}
    by_title = {_norm(it.get("title", "")): it for it in catalog if it.get("title")}

    verified_list: list[dict[str, Any]] = []
    seen: set[str] = set()

    for rec in ai_recs or []:
        if not isinstance(rec, dict):
            continue
        raw_title = str(rec.get("title") or "").strip()
        raw_num = re.sub(r"[^0-9]", "", str(rec.get("number") or ""))
        norm_t = _norm(raw_title)

        matched: dict[str, Any] | None = None
        # Title match takes precedence over AI-guessed number to prevent wrong hymnal number hallucinations!
        if norm_t and norm_t in by_title:
            matched = by_title[norm_t]
        elif norm_t:
            for k, item in by_title.items():
                if len(norm_t) >= 4 and (norm_t in k or k in norm_t):
                    matched = item
                    break
        if matched is None and raw_num and raw_num in by_num:
            # Accept by number only if title wasn't completely different
            cand = by_num[raw_num]
            if not norm_t or any(ch in _norm(cand["title"]) for ch in norm_t[:3]):
                matched = cand

        if matched is not None:
            key = _norm(f"{matched.get('number')}{matched.get('title')}")
            if key in seen:
                continue
            seen.add(key)
            entry = dict(matched)
            if rec.get("reason"):
                entry["reason"] = str(rec["reason"]).strip()
            if rec.get("timing"):
                entry["timing"] = str(rec["timing"]).strip()
            verified_list.append(entry)

    # Fill up to top_k with deterministic verified recommendations
    if len(verified_list) < top_k:
        for cand in recommend_verified_hymns(fallback_query, audience, custom_hymns, top_k=top_k + 3):
            if len(verified_list) >= top_k:
                break
            key = _norm(f"{cand.get('number')}{cand.get('title')}")
            if key not in seen:
                seen.add(key)
                verified_list.append(cand)

    return verified_list[:top_k]


def format_catalog_prompt_hint(
    query_text: str,
    audience: str = "discipleship",
    custom_hymns: list[dict[str, Any]] | None = None,
    limit: int = 12,
) -> str:
    """Format a compact verified candidate list to inject into LLM prompts so the model picks real hymns."""
    cands = recommend_verified_hymns(query_text, audience, custom_hymns, top_k=limit)
    lines: list[str] = []
    for c in cands:
        if c.get("kind") == "hymnal" and c.get("number"):
            lines.append(f"- [새찬송가 {c['number']}장] {c['title']} ({c.get('mood', '')}, {c.get('timing', '')})")
        else:
            artist = f" - {c['artist']}" if c.get("artist") else ""
            tag = "교회애창곡" if c.get("source") == "교회 등록 애창곡" else "CCM"
            lines.append(f"- [{tag}] {c['title']}{artist} ({c.get('mood', '')}, {c.get('timing', '')})")
    return "\n".join(lines)
