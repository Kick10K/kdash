"""Build mutually exclusive KDASH industries from KIND products and WICS cross-check.

KRICS supplies the hierarchy, not the proprietary issuer assignments. Product
rules are deliberately conservative and unresolved refinements remain reviewable.
The generated registry is reviewed/edited separately from automatic source data.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

import config as C
from industry_registry import write_group_files

ROOT = C.ROOT
WORK = ROOT / "work" / "krics"
REGISTRY = ROOT / "sectors" / "industry_classification.csv"
TAXONOMY = ROOT / "sectors" / "industry_taxonomy.csv"
REVIEW = WORK / "industry_review.csv"
SOURCE = "https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage"

# KDASH extensions to KRICS. A parent remains available when evidence is too
# broad to choose a narrower business.
EXTENSIONS = {
    "10102010": ["태양광", "풍력", "수력·기타 재생에너지"],
    "10102020": ["수소·연료전지"],
    "20101010": ["반도체 화학소재", "디스플레이 화학소재"],
    "20104010": ["희토류·영구자석", "구리·동합금", "알루미늄"],
    "30103030": ["원전·발전설비", "가스터빈·발전기", "산업용 부품", "발전·에너지설비 세부 확인"],
    "30104010": ["조선", "조선기자재", "선박 서비스·MRO"],
    "30105010": ["항공·방산 세부 확인"],
    "30201010": ["배터리 셀", "배터리 소재", "배터리 장비", "배터리 부품", "ESS·전력저장장치"],
    "30202010": ["전선·케이블"],
    "50201010": ["광통신 부품·장비"],
    "50201020": ["기판·PCB", "MLCC·수동소자", "카메라·광학 부품", "전자부품·모듈", "컴퓨터·주변기기", "모바일 부품"],
    "50301010": ["메모리반도체", "시스템반도체 설계", "파운드리", "반도체 세부 확인", "메모리 모듈", "반도체 유통"],
    "50301020": ["반도체 전공정 장비", "반도체 후공정 장비", "반도체 공정 부품", "반도체 패키징·테스트", "반도체 비화학소재"],
    "50302010": ["디스플레이 패널", "디스플레이 장비·부품"],
    "50101010": ["사이버보안", "기업용 소프트웨어"],
    "50401010": ["IT서비스/SI", "클라우드·데이터센터"],
    "80102030": ["의료AI", "디지털 헬스케어"],
    "80101010": ["미용 의료기기", "진단 의료기기"],
    "80202010": ["바이오의약품", "바이오 CDMO", "유전체·진단", "임상시험·연구서비스"],
    "30501010": ["지주회사"],
    "60104020": ["전자결제·핀테크"],
    "90202010": ["인터넷 플랫폼"],
}

# WICS industry cross-check as a broad fallback, never a thematic membership.
# Values are KRICS codes or KDASH labels. Unrefined heterogeneous groups receive
# a review flag, particularly where KIND and the WICS description differ.
BASE = {
    "IT서비스":"50401010", "가구":"70203010", "가스유틸리티":"10301020",
    "가정용기기와용품":"70201020", "가정용품":"70103010", "건강관리기술":"80102030",
    "건강관리업체및서비스":"80102010", "건강관리장비와용품":"80101010",
    "건설":"30102020", "건축자재":"20102020", "건축제품":"30101010",
    "게임엔터테인먼트":"90302010", "광고":"90203010", "교육서비스":"70205010",
    "기계":"30103030", "기타금융":"60104010", "다각화된소비자서비스":"70205020",
    "다각화된통신서비스":"90101010", "담배":"70102020", "도로와철도운송":"30402010",
    "디스플레이장비및부품":"디스플레이 장비·부품", "디스플레이패널":"디스플레이 패널",
    "레저용장비와제품":"70204030", "무선통신서비스":"90102010", "무역회사와판매업체":"30401010",
    "문구류":"30301020", "반도체와반도체장비":"반도체 세부 확인", "방송과엔터테인먼트":"90301010",
    "백화점과일반상점":"70206010", "복합기업":"30501010", "복합유틸리티":"10301010",
    "부동산":"60202010", "비철금속":"20104010", "사무용전자제품":"30301020",
    "상업서비스와공급품":"30302010", "생명과학도구및서비스":"80101020", "생명보험":"60102010",
    "생물공학":"80202010", "석유와가스":"10101020", "섬유,의류,신발,호화품":"70202020",
    "소프트웨어":"50101010", "손해보험":"60102020", "식품":"70101020",
    "식품과기본식료품소매":"70105020", "양방향미디어와서비스":"90202010",
    "에너지장비및서비스":"발전·에너지설비 세부 확인", "우주항공과국방":"항공·방산 세부 확인",
    "운송인프라":"30403020", "은행":"60101010", "음료":"70101030", "인터넷과카탈로그소매":"70206020",
    "자동차":"40102010", "자동차부품":"40101020", "전기유틸리티":"10301010", "전기장비":"30202010",
    "전기제품":"30202010", "전문소매":"70206020", "전자장비와기기":"50201020", "전자제품":"70201010",
    "제약":"80201010", "조선":"30104010", "종이와목재":"20105010", "증권":"60103010",
    "창업투자":"60103020", "철강":"20103010", "출판":"90203020", "카드":"60104010",
    "컴퓨터와주변기기":"컴퓨터·주변기기", "통신장비":"50201010", "판매업체":"70206020",
    "포장재":"20106010", "항공사":"40201030", "항공화물운송과물류":"30403020", "해운사":"30402020",
    "핸드셋":"모바일 부품", "호텔,레스토랑,레저":"70204020", "화장품":"70104010", "화학":"20101030",
}

# Exact exchange-industry matches resolve a known activity even where WICS is
# broad. Product-specific rules below may refine these.
KIND_BASE = {
    "컴퓨터 프로그래밍, 시스템 통합 및 관리업":"IT서비스/SI",
    "일차전지 및 이차전지 제조업":"30201010",
    "항공기,우주선 및 부품 제조업":"30105010",
    "무기 및 총포탄 제조업":"30105020",
    "절연선 및 케이블 제조업":"전선·케이블",
    "선박 및 보트 건조업":"조선",
    "전기 통신업":"90101010",
    "자동차용 엔진 및 자동차 제조업":"40102010",
    "자동차 신품 부품 제조업":"40101020",
    "자동차 차체나 트레일러 제조업":"40101020",
    "자동차 재제조 부품 제조업":"40101020",
    "항공 여객 운송업":"40201030",
    "해상 운송업":"30402020",
    "도로 화물 운송업":"30402010",
    "육상 여객 운송업":"40201010",
    "시멘트, 석회, 플라스터 및 그 제품 제조업":"20102020",
    "1차 철강 제조업":"20103010",
    "1차 비철금속 제조업":"20104010",
    "석유 정제품 제조업":"10101020",
    "알코올음료 제조업":"70102010",
    "비알코올음료 및 얼음 제조업":"70101030",
    "담배 제조업":"70102020",
    "연료용 가스 제조 및 배관공급업":"10301020",
    "전기업":"10301010",
    "은행 및 저축기관":"60101010",
    "재 보험업":"60102030",
    "오디오물 출판 및 원판 녹음업":"90301030",
    "광고업":"90203010",
    "텔레비전 방송업":"90201010",
    "서적, 잡지 및 기타 인쇄물 출판업":"90203020",
    "일반 교습 학원":"70205010",
    "교육지원 서비스업":"70205010",
    "가구 제조업":"70203010",
    "의약품 제조업":"80201010",
    "의료용 기기 제조업":"80101010",
    "의료용품 및 기타 의약 관련제품 제조업":"80101020",
    "기초 의약물질 제조업":"80201010",
    "부동산 임대 및 공급업":"60202010",
    "비료, 농약 및 살균, 살충제 제조업":"20101040",
    "펄프, 종이 및 판지 제조업":"20105010",
    "골판지, 종이 상자 및 종이용기 제조업":"20105020",
    "제재 및 목재 가공업":"20105030",
    "나무제품 제조업":"20105030",
}

# More specific classifications only when KIND lists the business explicitly,
# and its broad WICS industry is compatible. No automatic thematic inference.
SEMI = {"반도체와반도체장비","전자장비와기기","화학","기계","디스플레이장비및부품","전자제품","핸드셋","컴퓨터와주변기기"}
TECH = {"IT서비스","소프트웨어","양방향미디어와서비스","컴퓨터와주변기기","통신장비"}
IND = {"기계","에너지장비및서비스","전기장비","전기제품","전자장비와기기","조선","건설","우주항공과국방"}
AUTO = {"자동차부품","자동차","전자장비와기기","전기제품","화학","기계","전기장비"}
HEALTH = {"건강관리기술","건강관리장비와용품","건강관리업체및서비스","생물공학","제약","생명과학도구및서비스","IT서비스","소프트웨어"}
RULES = [
    ("반도체 화학소재", SEMI, r"포토레지스트|감광제|반도체.{0,12}(케미칼|화학소재|특수가스|세정액|전구체|식각액|CMP 슬러리)|고순도.{0,8}(불화수소|특수가스)|반도체용.{0,8}(가스|화학)|반도체.{0,20}(화학재료|화학제품|CMP Slurry)|반도체 소재 및"),
    ("디스플레이 화학소재", SEMI, r"(OLED|디스플레이|LCD).{0,8}(발광소재|유기재료|화학소재|액정재료|발광재료)"),
    ("메모리반도체", SEMI, r"(?<!비)메모리반도체 제조|(?<!비)메모리 반도체 제조|DRAM 반도체 제조|D램 제조|낸드플래시 제조"),
    ("시스템반도체 설계", SEMI, r"팹리스|Fabless|시스템반도체 설계|반도체 설계.{0,8}IP|반도체 IP|디자인하우스|SoC 설계"),
    ("파운드리", SEMI, r"파운드리|Foundry|반도체 위탁생산"),
    ("반도체 전공정 장비", SEMI, r"(반도체|웨이퍼).{0,15}(증착장비|식각장비|세정장비|노광장비|전공정 장비|전공정장비)|CVD 장비|ALD 장비|반도체 증착|반도체 식각|\bALD\b|LP-CVD|드라이스트립|드라이클리닝|어닐링 장비|Etch System|증착용"),
    ("반도체 후공정 장비", SEMI, r"(반도체|웨이퍼).{0,15}(후공정장비|후공정 장비|패키징 장비|본딩장비|본딩 장비|검사장비|테스트장비)|다이 본더|와이어 본더|다이본더|테스트 핸들러|테스트핸들러|웨이퍼 테스터|Descum.{0,6}Reflow"),
    ("반도체 패키징·테스트", SEMI, r"메모리 반도체 테스트|비메모리 반도체 테스트|반도체.{0,10}(패키징 서비스|패키징 및 테스트|조립 및 검사|패키징 사업|후공정 서비스|테스트 서비스|테스트 용역)|OSAT|반도체 패키지.{0,8}외주|반도체 테스트 및 패키징|반도체패키징|반도체패키지\(|^반도체 테스트$"),
    ("반도체 공정 부품", SEMI, r"반도체.{0,12}(장비용 부품|공정용 부품|장비부품|공정부품|소켓|쿼츠|세라믹 부품|진공 부품)|웨이퍼 이송로봇|반도체 테스트 소켓|Test Socket|Probe Card|Interface Board|실리콘부품|반도체 부품 세정|반도체 및 디스플레이 부품 제조|펠리클"),
    ("반도체 비화학소재", SEMI, r"실리콘 웨이퍼|반도체용 웨이퍼|반도체.{0,8}(실리콘 소재|쿼츠 소재|세라믹 소재|석영유리)|고순도 흑연제품"),
    ("기판·PCB", SEMI, r"인쇄회로기판|PCB|반도체.{0,6}기판|패키지기판|패키지 기판|FPCB|연성회로기판|반도체 패키지용 Substrate"),
    ("MLCC·수동소자", SEMI|IND, r"MLCC|적층세라믹콘덴서|수동소자|적층 세라믹|칩 저항|칩저항"),
    ("카메라·광학 부품", SEMI|AUTO, r"카메라모듈|카메라 모듈|광학렌즈|광학 렌즈|렌즈모듈"),
    ("광통신 부품·장비", {"통신장비","전자장비와기기","핸드셋"}, r"광트랜시버|광트랜시버|광통신|광섬유|광케이블|광모듈|광소자|광전송장비"),
    ("사이버보안", TECH, r"정보보안|사이버보안|PKI솔루션|공인인증서|보안 솔루션|보안솔루션|암호화 솔루션|침입방지|방화벽|보안 프로그램|보안 제품|네트워크 보안|단말 보안|디지털 인증"),
    ("IT서비스/SI", TECH, r"시스템 통합|시스템통합|시스템 구축|시스템구축|ITO|IT 아웃소싱|IT서비스|IT 서비스"),
    ("클라우드·데이터센터", TECH, r"데이터센터 운영|데이터센터 구축|클라우드 서비스|클라우드 인프라|클라우드 플랫폼|MSP|AI클라우드|도메인,호스팅|인터넷연동서비스"),
    ("기업용 소프트웨어", TECH, r"ERP|기업용 소프트웨어|그룹웨어|오피스 소프트웨어|문서 솔루션|업무용 소프트웨어"),
    ("태양광", IND|AUTO|{"화학"}, r"태양광.{0,8}(발전|모듈|셀|웨이퍼|인버터|패널|장치|설비)|태양전지"),
    ("풍력", IND|{"철강","비철금속"}, r"풍력.{0,8}(발전|타워|블레이드|기자재|하부구조물|부품)"),
    ("수소·연료전지", IND|AUTO|{"화학"}, r"^연료전지$|연료전지.{0,8}(발전|시스템|스택|제조|모듈)|수전해.{0,8}(설비|장비|시스템)|수소생산 설비"),
    ("원전·발전설비", IND|{"철강"}, r"원자력.{0,8}(발전|설비|기자재|부품|정비)|원전.{0,8}(기자재|설비|부품|정비|보조기기)|원자로|원자력 발전|원전용계측기|원전용 계측기"),
    ("가스터빈·발전기", IND, r"가스터빈|가스 터빈|발전용 터빈"),
    ("30202020", IND, r"변압기|배전반|송배전|전력용 차단기|고압 차단기|초고압"),
    ("전선·케이블", IND|{"비철금속"}, r"전력케이블|전력 케이블|전선 제조|전력선|초고압 케이블"),
    ("조선기자재", IND|{"철강"}, r"선박용.{0,12}(엔진|부품|기자재|밸브|펌프|보냉재|배관)|조선기자재|선박기자재|선박엔진|선박 블록"),
    ("30105010", IND|{"전자장비와기기","비철금속"}, r"우주발사체|인공위성.{0,6}(제작|개발|제조|시스템)|항공기.{0,6}(부품|제조|조립|치공구)|우주항공.{0,12}(부품|합금|소재)"),
    ("30105020", IND, r"방산.{0,6}(장비|부품|전자|체계|제품)|군용.{0,8}(장비|차량|통신)|무기체계|탄약|유도무기|탄두"),
    ("30103040", IND|AUTO|SEMI, r"산업용 로봇|산업용로봇|협동로봇|서비스로봇|로봇 엑츄에이터|로봇 액추에이터|로봇 소프트웨어|취출로봇|제조용 로봇|중대형 로봇|청소로봇|로봇 솔루션|로봇 모듈화|물류자동화|로봇용.{0,10}(감속기|센서|구동기|제어장치)|로봇 제조|로봇 시스템"),
    ("배터리 셀", AUTO|IND|{"화학"}, r"(이차전지|2차전지|리튬이온|리튬이온전지|배터리).{0,8}(셀 제조|셀 생산|전지 제조)|리튬이온전지 제조|리튬이온배터리 제조"),
    ("배터리 소재", AUTO|IND|{"화학","비철금속"}, r"양극재|양극활물질|음극재|음극활물질|전구체|이차전지.{0,10}(분리막|전해액|동박|소재)|2차전지.{0,10}(분리막|전해액|동박|소재)|배터리.{0,8}(분리막|전해액|동박|소재)"),
    ("배터리 장비", AUTO|IND|SEMI, r"(이차전지|2차전지|배터리).{0,10}(제조장비|생산장비|공정장비|검사장비|조립장비|자동화장비|설비|장비|믹싱시스템)"),
    ("배터리 부품", AUTO|IND, r"(이차전지|2차전지|배터리).{0,10}(부품|캔|케이스|탭|캡 어셈블리)"),
    ("희토류·영구자석", {"비철금속","화학","기계","전자장비와기기","자동차부품"}, r"희토류|네오디뮴|NdFeB|희토류 영구자석"),
    ("구리·동합금", {"비철금속","철강"}, r"동합금|구리.{0,6}(제조|가공|제품)|동판|동봉|동관"),
    ("알루미늄", {"비철금속","철강","포장재"}, r"알루미늄.{0,8}(압연|압출|합금|주조|박|판|가공)"),
    ("의료AI", HEALTH, r"의료AI|의료 AI|AI 의료|인공지능.{0,8}(의료|진단|영상 판독)|AI.{0,8}(영상 판독|의료영상|진단 솔루션|진단소프트웨어|병리)|의료영상.{0,8}인공지능"),
    ("디지털 헬스케어", HEALTH, r"디지털 헬스케어|디지털헬스케어|원격의료|원격진료|헬스케어 플랫폼|의료정보시스템|병원정보시스템"),
    ("미용 의료기기", HEALTH, r"피부미용.{0,8}(의료기기|기기|장비)|미용의료기기|미용 의료기기|미용 레이저|피부 리프팅|피부과용 레이저"),
    ("진단 의료기기", HEALTH, r"체외진단.{0,6}(기기|장비)|진단장비|진단 장비|영상진단장비|초음파 진단기"),
    ("바이오 CDMO", HEALTH, r"바이오의약품.{0,8}(위탁생산|위탁개발)|CDMO|항체 의약품 위탁"),
    ("임상시험·연구서비스", HEALTH, r"임상시험.{0,6}(수탁|대행|서비스)|임상시험수탁|CRO"),
    ("유전체·진단", HEALTH, r"유전체.{0,8}(분석|진단|검사)|유전자.{0,8}(진단|검사)|분자진단|유전질환 진단"),
    ("바이오의약품", HEALTH, r"항체치료제|항체 치료제|세포치료제|유전자치료제|항체의약품|바이오시밀러|바이오의약품"),
    ("전자결제·핀테크", TECH|{"기타금융","창업투자","증권"}, r"전자결제|간편결제|전자화폐|전자지불|페이먼트서비스|간편현금결제|전화결제|결제대행|결제 대행|전자지급|결제 서비스|전자금융"),
    ("인터넷 플랫폼", TECH, r"인터넷 광고|검색 서비스|검색광고|포털 서비스|인터넷 포털"),
    ("지주회사", set(BASE), r"^지주회사(?:,경영자문컨설팅)?$|^지주 회사$|^순수지주회사$|^지주사업$|^경영자문 및 지주사업$"),
]

# Reviewed business cases from the earlier user review and public issuer
# disclosures. An explicit source reason accompanies each exception.
OVERRIDES = {
    "005930": ("메모리반도체","공시상 반도체 DS 사업·메모리 중심의 시장 분류","https://www.samsung.com/global/ir/"),
    "000660": ("메모리반도체","DRAM·NAND 메모리 제조","https://www.skhynix.com/"),
    "009150": ("MLCC·수동소자","MLCC 중심 수동소자 사업 및 패키지 기판","https://www.samsungsem.com/"),
    "034020": ("원전·발전설비","발전설비 및 원자력 주기기","https://www.doosanenerbility.com/"),
    "018260": ("IT서비스/SI","기업 IT서비스 및 시스템 구축","https://www.samsungsds.com/"),
    "064400": ("IT서비스/SI","시스템 구축·운영 및 DX","https://www.lgcns.com/"),
    "307950": ("IT서비스/SI","IT서비스와 차량 소프트웨어; SI 분류 사용자 기준","https://www.hyundai-autoever.com/"),
    "003550": ("지주회사","KIND 주요제품 지주회사","https://www.lg.co.kr/"),
    "035720": ("인터넷 플랫폼","인터넷 광고·플랫폼","https://www.kakaocorp.com/"),
    "035420": ("인터넷 플랫폼","검색·광고 및 플랫폼","https://www.navercorp.com/"),
    "030200": ("90101010","유무선 통신","https://corp.kt.com/"),
    "347700": ("30105010","우주항공 특수합금 공급 중심으로 사업 변경","https://kind.krx.co.kr/external/dst/irReference/18943/KOR_Sphere_IR%20BOOK_NDR_20260724.pdf"),
    "127120": ("유전체·진단","2026년 1~9월 유전체 분석이 매출 대부분; 영구자석 계약은 신규 사업","https://www.fieldnews.kr/news/articleView.html?idxno=33247"),
    "041020": ("기업용 소프트웨어","오피스 소프트웨어 사업","https://samara.kr/disclosure/20260814004130"),
    "340810": ("사이버보안","AI 영상인식·인증 기술","https://secern.ai/home-2/"),
    "288980": ("기업용 소프트웨어","IT 이상탐지 소프트웨어","https://samara.kr/disclosure/20260814002441"),
    "393210": ("IT서비스/SI","대학·기업 시스템 구축","https://www.tomatosystem.co.kr/"),
    "033230": ("IT서비스/SI","IT 인프라 및 시스템 통합","https://www.insunginfo.co.kr/"),
    "223250": ("임상시험·연구서비스","임상시험 수탁","https://dreamcis.com/"),
    "084650": ("유전체·진단","유전체 진단검사","https://samara.kr/disclosure/20260814003933"),
    "272210": ("30105020","방산전자 사업 중심","https://www.hanwha.co.kr/business/manufacture/systems.do"),
    "047810": ("30105010","항공기·우주체계 제조","https://www.koreaaero.com/"),
    "003490": ("40201030","항공 여객·화물 운송","https://www.koreanair.com/"),
    "011210": ("40101020","자동차 부품 사업","https://www.hyundai-wia.com/"),
    "001430": ("20103010","특수강 사업 중심","https://www.seahbesteel.co.kr/"),
    "005290": ("반도체 화학소재","반도체·디스플레이용 감광제 등 화학소재","https://www.dongjin.com/"),
    "285490": ("희토류·영구자석","2026년 반기보고서 영구자석 응용제품이 주력","https://samara.kr/disclosure/20260814002575"),
    "053800": ("사이버보안","회사 공식 사업영역: 엔드포인트·네트워크 보안","https://company.ahnlab.com/kr/company/business.do"),
    "263860": ("사이버보안","IR 자료: NAC·EDR 네트워크 보안 제품","https://www.genians.co.kr/hubfs/00genian/IR/20260127_IRA_GENIANS.pdf"),
    "328130": ("의료AI","AI 의료영상 판독","https://www.lunit.io/"),
    "338220": ("의료AI","AI 의료영상·생체신호 분석","https://www.vuno.co/"),
    "322510": ("의료AI","AI 뇌졸중 영상 분석","https://www.jlkgroup.com/"),
}

# Product disclosures and reviewed company business descriptions. These are
# evidence-based hand corrections to the initial automated classification.
PRODUCT_REVIEW = {
    "036930": ("반도체 전공정 장비","KIND: ALD 장비"),
    "403870": ("반도체 전공정 장비","KIND: 고압 수소 어닐링 장비"),
    "240810": ("반도체 전공정 장비","반도체 증착 장비; KIND 반도체 제조용 기계"),
    "319660": ("반도체 전공정 장비","KIND: 드라이스트립·드라이클리닝"),
    "084370": ("반도체 전공정 장비","KIND: LP-CVD 증착 장비"),
    "089970": ("반도체 전공정 장비","KIND: Poly Etch System"),
    "031980": ("반도체 후공정 장비","KIND: Descum·Reflow"),
    "232140": ("반도체 후공정 장비","KIND: 메모리 웨이퍼 테스터"),
    "089030": ("반도체 후공정 장비","KIND: 반도체 테스트 핸들러"),
    "067310": ("반도체 패키징·테스트","KIND: 반도체 패키징"),
    "036540": ("반도체 패키징·테스트","KIND: 반도체 패키지"),
    "131970": ("반도체 패키징·테스트","KIND: 반도체 테스트"),
    "131290": ("반도체 공정 부품","KIND: Probe Card·Test Socket"),
    "425420": ("반도체 공정 부품","KIND: Test Socket"),
    "166090": ("반도체 공정 부품","KIND: 실리콘·세라믹 부품"),
    "183300": ("반도체 공정 부품","KIND: 반도체 부품 세정·코팅"),
    "101490": ("반도체 비화학소재","KIND: 블랭크마스크"),
    "074600": ("반도체 비화학소재","KIND: 반도체용 석영유리"),
    "064760": ("반도체 비화학소재","KIND: 반도체 공정용 고순도 흑연"),
    "357780": ("반도체 화학소재","KIND: 반도체·디스플레이 화학재료"),
    "195870": ("기판·PCB","KIND: 반도체 패키지용 Substrate"),
    "007660": ("기판·PCB","고다층 PCB 제조"),
    "000990": ("파운드리","반도체 위탁생산 사업"),
    "440110": ("시스템반도체 설계","KIND: SSD 컨트롤러"),
    "080220": ("시스템반도체 설계","모바일 메모리 팹리스 설계"),
    "207940": ("바이오 CDMO","바이오의약품 위탁개발·생산"),
    "298040": ("30202020","변압기·중전기 장비"),
    "010120": ("30202020","전력용 배전·자동화 설비"),
    "010060": ("지주회사","지주회사로 전환; KIND 기타 금융업"),
    "034730": ("지주회사","그룹 지주사업"),
    "078930": ("지주회사","그룹 지주사업"),
    "402340": ("지주회사","반도체·ICT 투자 지주"),
    "108490": ("30103040","KIND: 로봇 액추에이터·로봇 플랫폼"),
    "079900": ("30103010","KIND: 콘크리트 펌프카"),
    "241560": ("30103010","KIND: Compact·Heavy Equipment"),
    "267270": ("30103010","KIND: 굴삭기·휠로더"),
    "002900": ("30103020","KIND: 농기계"),
    "380550": ("의료AI","의료영상·뇌질환 분석 제품"),
    "384470": ("의료AI","KIND: 의료영상 진단보조 솔루션"),
    "071200": ("디지털 헬스케어","KIND: 의료영상저장전송시스템"),
    "032620": ("디지털 헬스케어","KIND: 의사랑 의료정보시스템"),
    "336260": ("수소·연료전지","KIND: 연료전지"),
    "052400": ("전자결제·핀테크","KIND: 전자화폐·수집/정산시스템"),
    "294570": ("전자결제·핀테크","KIND: 페이먼트서비스 65.2%"),
    "035600": ("전자결제·핀테크","KIND: 전자지불서비스"),
    "064260": ("전자결제·핀테크","KIND: 유무선 전화결제"),
}

PRODUCT_GROUPS = {
    "반도체 전공정 장비": "144960 036200 083310 382800 322310 451220 281820 110990 212710 168360",
    "반도체 후공정 장비": "089890 025560 323350 089790 053610 039030 412350 064290 003160 092870 058470",
    "반도체 공정 부품": "101160 388210 098120 160980 114810 417840 0162D0 041520 272110 345290 402490 147760 227950 424980 452160 311320 348350 052900 060310 252990 083450 396470 030530 045100 029460 039440 159010 417840 264660",
    "반도체 비화학소재": "024850 077360 033160 355150",
    "반도체 화학소재": "170920 104830 112290 445180 489500 171010 004710",
    "반도체 패키징·테스트": "061970 033170 405100 200470 119830",
    "시스템반도체 설계": "490470 094170 399720 452430 094360 200710 059120 054450 032580 052860 102120 093640 418420 234030 117670 087600 317120 464500 101400 303030 445090 396270",
    "메모리 모듈": "078350 226590 064520",
    "반도체 유통": "077500 254490 093520 142210",
    "디스플레이 장비·부품": "079370 071280 083930 079810",
    "MLCC·수동소자": "043260 001820 005680 009470 036010",
    "30103040": "108490 466100 388720 090360 117730 056080 475400 468670 0035S0 0135S0",
    "30103010": "036890 079900 241560 267270",
    "원전·발전설비": "083650 126720 105840",
    "배터리 소재": "005070 121600 365340",
    "배터리 장비": "412540 302430 382480",
    "ESS·전력저장장치": "107640 417200 273940 126730",
    "30202020": "017510 388050 199820 042370",
    "전자결제·핀테크": "234340 060250 377300",
    "카메라·광학 부품": "011070",
    "배터리 셀": "373220 006400",
    "조선": "009540 097230",
    "선박 서비스·MRO": "443060",
    "조선기자재": "017960 077970 033500",
    "사이버보안": "053800 263860 136540 067920 049470 208350 203650 053350 170790",
    "기판·PCB": "353200 008060 007810 356860",
}
for _label, _tickers in PRODUCT_GROUPS.items():
    for _ticker in _tickers.split():
        # Only fill cases where a more specifically reasoned review is absent.
        PRODUCT_REVIEW.setdefault(_ticker, (_label, "KIND 주요제품 및 사업 분야 교차 검토"))

THEME_TAGS = {
    "018260":"AI·클라우드", "064400":"AX·클라우드·스마트팩토리",
    "307950":"차량 소프트웨어·스마트팩토리", "034020":"SMR·발전설비",
    "009150":"반도체 패키지 기판", "005290":"반도체·디스플레이 소재",
    "127120":"희토류·영구자석(신규사업)", "285490":"희토류·영구자석",
    "047050":"희토류·영구자석(신규사업)", "229640":"희토류 금속화(신규사업)",
    "347700":"우주항공 특수합금", "272210":"위성통신·방산",
    "011300":"희토류 영구자석(사업 전환 검토)",
}

def read_taxonomy(path):
    ns = {"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    result = {}
    with ZipFile(path) as archive:
        strings = ["".join(t.text or "" for t in node.findall(".//m:t", ns))
                   for node in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("m:si", ns)]
        root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        previous = {}
        for row in root.findall(".//m:row", ns):
            cells = {}
            for cell in row.findall("m:c", ns):
                value = cell.find("m:v", ns)
                if value is None or value.text is None:
                    continue
                text = strings[int(value.text)] if cell.get("t") == "s" else value.text
                cells[cell.get("r")[0]] = text.split("\n")[0].strip()
            if not cells.get("H","").isdigit():
                continue
            previous.update(cells)
            code = "".join(previous[key].zfill(2) for key in "ACEH")
            result[code] = {"code":code,"major":previous["B"],"group":previous["D"],"industry":previous["F"],
                            "leaf":previous["I"],"base_code":code,"type":"KRICS 기본 구조"}
    assert len(result) == 129
    for base, children in EXTENSIONS.items():
        for index, label in enumerate(children, 1):
            code = f"{base}-K{index:02d}"
            result[code] = {**result[base],"code":code,"leaf":label,"type":"KDASH 세분화"}
    assert len({r["leaf"] for r in result.values()}) == len(result)
    return result

def read_kind(path):
    soup = BeautifulSoup(path.read_bytes().decode("cp949"), "html.parser")
    result = {}
    for row in soup.select("table tr")[1:]:
        fields = [cell.get_text(" ", strip=True) for cell in row.select("td")]
        if len(fields) < 6 or fields[1] not in ("유가","코스닥"):
            continue
        name, market, ticker, industry, products, listed = fields[:6]
        ticker = ticker.zfill(6)
        result[ticker] = {"name":name,"market":market,"kind_industry":industry,"products":products,"listed":listed}
    return result

def write_csv(path, rows, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

def classify(ticker, kind_row, wics, taxonomy):
    names = {row["leaf"]:code for code,row in taxonomy.items()}
    def resolve(value):
        return value if value in taxonomy else names[value]
    product = kind_row["products"]
    kind = kind_row["kind_industry"]
    if ticker in OVERRIDES:
        code, reason, source = OVERRIDES[ticker]
        return resolve(code), "개별 검토", reason, source, ""
    if ticker in PRODUCT_REVIEW:
        label, reason = PRODUCT_REVIEW[ticker]
        return resolve(label), "제품 근거", reason, SOURCE, ""
    matches = []
    for target, industry_set, pattern in RULES:
        if wics in industry_set and (match := re.search(pattern, product, re.IGNORECASE)):
            matches.append((resolve(target), match.group(0)))
    unique = dict(matches)
    exact = KIND_BASE.get(kind)
    base = resolve(BASE[wics]) if wics in BASE else None
    if exact:
        exact = resolve(exact)
    if len(unique) == 1:
        code, word = next(iter(unique.items()))
        # If the exchange activity and the product cue are in different broad
        # sectors, preserve the candidate but flag it for financial verification.
        disagreement = exact and taxonomy[exact]["major"] != taxonomy[code]["major"]
        return code, "추가 검토" if disagreement else "제품 근거", f"KIND 주요제품: {word}", SOURCE, ""
    if len(unique) > 1:
        reason = "복수 제품 후보: " + ", ".join(taxonomy[x]["leaf"] for x in unique)
        if exact in unique:
            return exact, "추가 검토", reason, SOURCE, reason
        # Keep the WICS-based broad category until business revenue shares
        # distinguish the candidate products.
        return exact or base, "추가 검토", reason, SOURCE, reason
    if exact:
        status = "업종 근거" if not base or taxonomy[exact]["major"] == taxonomy[base]["major"] else "추가 검토"
        return exact, status, f"KIND 업종: {kind}", SOURCE, "" if status=="업종 근거" else f"WICS: {wics}"
    if base:
        return base, "추가 검토", f"WICS 소분류: {wics}; 세부 제품 검토 필요", SOURCE, ""
    return None, "미분류", "출처에서 유효한 업종 미확인", SOURCE, ""

def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--kind", type=Path, default=WORK/"kind-list.raw")
    parser.add_argument("--wics", type=Path, default=WORK/"wics-crosscheck.csv")
    parser.add_argument("--as-of", default=None)
    parser.add_argument("--replace", action="store_true", help="검토한 기존 등록부까지 재작성")
    args = parser.parse_args()
    taxonomy = read_taxonomy(WORK/"2026-krics-structure-korean_KRX.xlsx")
    kind = read_kind(args.kind)
    with args.wics.open(encoding="utf-8") as f:
        wics_rows = {r["ticker"]:r for r in csv.DictReader(f)}
    last_path = max(C.RAW_DIR.glob("????-??-??.json.gz"))
    snapshot = json.load(gzip.open(last_path, "rt", encoding="utf-8"))
    stocks = snapshot["stocks"]
    as_of = args.as_of or snapshot["date"]
    assert set(kind) <= set(stocks)
    existing = {}
    if REGISTRY.exists() and not args.replace:
        with REGISTRY.open(encoding="utf-8") as handle:
            existing = {row["ticker"]:row for row in csv.DictReader(handle)}
    companies = {}
    for code,krow in kind.items():
        if "스팩" in stocks[code]["n"] or "기업인수목적" in stocks[code]["n"]:
            companies[code] = (None, "제외", "기업인수목적회사", SOURCE, "")
            continue
        companies[code] = classify(code,krow,wics_rows.get(code,{}).get("wics_industry",""),taxonomy)
    rows = []
    for ticker,stock in sorted(stocks.items()):
        underlying = ticker if ticker in kind else ticker[:5]+"0"
        krow = kind.get(underlying, {})
        if underlying not in companies:
            verdict = (None,"미분류","KIND 법인 또는 우선주 원종목 확인 필요",SOURCE,"")
        else:
            verdict = companies[underlying]
        code,status,reason,source,ambiguity = verdict
        tax = taxonomy.get(code,{})
        rows.append({"ticker":ticker,"name":stock["n"],"market":stock["m"],"issuer_ticker":underlying,
                     "kind_industry":krow.get("kind_industry",""),"products":krow.get("products",""),
                     "wics_industry":wics_rows.get(ticker,{}).get("wics_industry",""),
                     "code":code or "","major":tax.get("major",""),"group":tax.get("group",""),
                     "industry":tax.get("industry",""),"sector":tax.get("leaf",""),
                     "status":status,"reason":reason,"source":source,"as_of":as_of,
                     "theme":THEME_TAGS.get(underlying,""),"ambiguity":ambiguity,"cap":stock.get("cap",0)})
    # Source refreshes add new listings while preserving reviewed assignments.
    for row in rows:
        old = existing.get(row["ticker"])
        if not old:
            continue
        if old["code"] and old["code"] not in taxonomy:
            raise ValueError(f"기존 업종코드 없음: {old['code']}")
        reviewed = taxonomy.get(old["code"], {})
        for key in ("code","sector","status","reason","source","as_of","theme"):
            row[key] = old[key]
        for key in ("major","group","industry"):
            row[key] = reviewed.get(key,"")
        if old["name"] != row["name"] and row["code"]:
            row["status"] = "추가 검토"
            row["ambiguity"] = "법인명 변경; 사업 변경 여부 확인"
    # The registry is the mutable source of truth. Full exchange product text
    # goes into the private review worksheet, not the public dashboard repo.
    write_csv(REGISTRY, rows, ["ticker","name","issuer_ticker","code","sector","status","reason","source","as_of","theme"])
    write_csv(TAXONOMY, taxonomy.values(), ["code","major","group","industry","leaf","base_code","type"])
    write_csv(REVIEW, rows, ["ticker","name","market","issuer_ticker","major","group","industry","sector","code","status","cap","kind_industry","products","wics_industry","reason","source","as_of","theme","ambiguity"])
    active = Counter(row["sector"] for row in rows if row["sector"])
    write_group_files(rows,taxonomy)
    print("classifications",len(rows),Counter(row["status"] for row in rows),"active leaves",len(active),"taxonomy",len(taxonomy))
    print("unclassified",[(r["ticker"],r["name"]) for r in rows if r["status"]=="미분류"])
    print("top sectors",active.most_common(15))

if __name__ == "__main__":
    main()
