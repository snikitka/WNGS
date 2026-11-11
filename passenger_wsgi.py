# import imp
# import os
# import sys
#
#
# sys.path.insert(0, os.path.dirname(__file__))
#
# wsgi = imp.load_source('wsgi', 'main.py')
# application = wsgi.app
import os
os.environ['DATABASE_URL'] = 'mysql+pymysql://bnteamby_wings_host:azsxdcqawsed@localhost:3306/bnteamby_wings'
from app import app as application
