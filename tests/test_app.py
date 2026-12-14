from datetime import date, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from app.core import connect, store, seed, purchases, clusters, parse_form4
from app.ingest import extract_xml, index_entries
from app.main import app

TODAY=date(2026,12,13)

def test_cluster_and_distinct_insiders(tmp_path):
    db=connect(tmp_path/'test.db'); seed(db,TODAY)
    rows=purchases(db,'demo',TODAY)
    result=clusters(rows)
    assert len(result)==1
    assert result[0]['insider_count']==3
    assert result[0]['transaction_count']==4
    assert Decimal(result[0]['purchase_value'])==Decimal('1005000')
    assert not clusters(rows,window=2)
    assert not clusters(rows,min_insiders=4)
    assert not clusters(rows,min_value=Decimal('2000000'))
    assert not clusters([r for r in rows if r['insider_id']=='Alex Example'],min_insiders=2)
    assert not purchases(db,'sec',TODAY)
    db.close()

def test_no_future_filing_and_dedupe(tmp_path):
    db=connect(tmp_path/'test.db'); seed(db,TODAY)
    assert not clusters(purchases(db,'demo',TODAY-timedelta(days=1)))
    rows=purchases(db,'demo',TODAY)
    assert store(db,rows)==0
    db.close()

XML='''<ownershipDocument><documentType>4</documentType><issuer><issuerCik>000123</issuerCik><issuerName>Test Inc</issuerName><issuerTradingSymbol>TST</issuerTradingSymbol></issuer><reportingOwner><reportingOwnerId><rptOwnerCik>000456</rptOwnerCik><rptOwnerName>Test Owner</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isOfficer>1</isOfficer><isDirector>0</isDirector><officerTitle>CEO</officerTitle></reportingOwnerRelationship></reportingOwner><nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-12-11</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>100</value></transactionShares><transactionPricePerShare><value>12.50</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>'''

def test_parser():
    rows=parse_form4(XML,'123','2026-12-12','https://www.sec.gov/test')
    assert len(rows)==1 and rows[0]['insider_id']=='456' and rows[0]['price']=='12.50'
    assert parse_form4(XML.replace('<transactionCode>P','<transactionCode>A'),'123','2026-12-12','')==[]
    assert parse_form4(XML.replace('<documentType>4','<documentType>4/A'),'123','2026-12-12','')==[]
    assert parse_form4(XML.replace('<isOfficer>1','<isOfficer>0'),'123','2026-12-12','')==[]
    assert extract_xml('<DOCUMENT><XML>'+XML+'</XML></DOCUMENT>')==XML

def test_index():
    line='123|Test Inc|4|2026-12-11|edgar/data/123/0000000123-26-000001.txt'
    assert len(list(index_entries(line+'\n'+line+'\n'+line.replace('|4|','|4/A|'))))==1

def test_api(tmp_path,monkeypatch):
    path=tmp_path/'api.db';monkeypatch.setenv('INSIDERPULSE_DB',str(path))
    db=connect(path);seed(db,TODAY);db.close()
    with TestClient(app) as client:
        assert client.get('/').status_code==200
        assert client.get('/static/dashboard.js').status_code==200
        response=client.get('/api/dashboard?as_of=2026-12-13')
        assert response.status_code==200
        assert response.json()['stats']['clusters']==1
        assert client.get('/api/dashboard?source=sec&as_of=2026-12-13').json()['stats']['purchases']==0
        assert client.get('/api/dashboard?window=0').status_code==422
