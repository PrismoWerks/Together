"""Together connects each parent to only their own Supperlist account."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from together.core import Store
from together.supperlist_connector import Connector, ConnectorError


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store=Store(Path(folder.name)/"private"/"together.sqlite")
        self.parent_one=self.store.add_user("parent_one","Parent One","a long password 123")
        self.parent_two=self.store.add_user("parent_two","Parent Two","another long password 123")
        self.connector=Connector(self.store)

    def connect(self,user,account):
        with patch('together.supperlist_connector._request',return_value={
            'token':'a'*43,'account_id':account,'username':account.split('-')[0],
            'display_name':account.split('-')[0].title(),
            'scopes':['meal.read.own'],
            'expires_at':int(time.time())+3600}) as request:
            result=self.connector.connect(user,'b'*43)
        self.assertTrue(result['connected'])
        self.assertEqual(request.call_args.args[0],'/api/account/redeem-code')

    def test_parent_connection_is_separate_and_never_returns_token(self):
        self.connect(self.parent_one,'parent_one-supperlist')
        self.assertFalse(self.connector.status(self.parent_two)['connected'])
        self.assertNotIn('token',self.connector.status(self.parent_one))
        with self.assertRaisesRegex(ConnectorError,'another parent'):
            self.connect(self.parent_two,'parent_one-supperlist')
        with self.assertRaisesRegex(ConnectorError,'own Supperlist'):
            self.connect(self.parent_one,'different-supperlist')
        self.connect(self.parent_two,'parent_two-supperlist')
        self.assertNotEqual(self.connector.status(self.parent_one)['account_id'],
                            self.connector.status(self.parent_two)['account_id'])

    def test_read_checks_source_account_and_strips_unexpected_fields(self):
        self.connect(self.parent_one,'parent_one-supperlist')
        result={'schema':'supperlist.meals.v1','account_id':'parent_one-supperlist',
                'revision':'1','recipes':[{'id':'tacos','title':'Tacos','servings':4,'secret':'x'}],
                'meals':[{'id':'one','account_id':'parent_one-supperlist','day':'2026-12-19',
                          'slot':'dinner','title':'Tacos','visibility':'private','pantry':'private'},
                         {'id':'two','account_id':'parent_two-supperlist','title':'Other'}]}
        with patch('together.supperlist_connector._request',return_value=result):
            view=self.connector.meals(self.parent_one,'2026-12-01','2026-12-31')
        self.assertEqual([row['id'] for row in view['meals']],['one'])
        self.assertNotIn('pantry',view['meals'][0])
        self.assertNotIn('secret',view['recipes'][0])
        with patch('together.supperlist_connector._request',return_value={**result,
                   'account_id':'parent_two-supperlist'}):
            with self.assertRaisesRegex(ConnectorError,'unexpected meal account'):
                self.connector.meals(self.parent_one,'2026-12-01','2026-12-31')

    def test_private_write_uses_owner_grant_and_rejects_shared_write(self):
        self.connect(self.parent_one,'parent_one-supperlist')
        meal={'day':'2026-12-19','slot':'dinner','title':'Tacos','recipe_id':'',
              'servings':4,'audience':'self','visibility':'private',
              'detail':'More lime','grocery_items':'Tortillas'}
        with self.assertRaisesRegex(ConnectorError,'permission'):
            self.connector.create_private_meal(self.parent_one,meal,'save-tacos-001')
        with self.store.db() as db:
            db.execute("UPDATE supperlist_connections SET scopes=? WHERE user_id=?",
                       ('meal.read.own,meal.write.own',self.parent_one))
        with self.assertRaisesRegex(ConnectorError,'Only private'):
            self.connector.create_private_meal(self.parent_one,
                {**meal,'visibility':'shared'},'save-tacos-001')
        with patch('together.supperlist_connector._request',return_value={
            'schema':'supperlist.meal.v1','meal':{'id':'meal-one',
                'account_id':'parent_one-supperlist','day':'2026-12-19','version':1}}) as request:
            created=self.connector.create_private_meal(self.parent_one,meal,'save-tacos-001')
        self.assertEqual(created['id'],'meal-one')
        self.assertEqual(request.call_args.args[:3],('/integrations/v1/meals','POST',
            {'op':'create','meal':meal}))
        self.assertEqual(request.call_args.args[4],'save-tacos-001')
        with patch('together.supperlist_connector._request',return_value={
            'schema':'supperlist.meal.v1','meal':{'id':'wrong',
                'account_id':'parent_two-supperlist'}}):
            with self.assertRaisesRegex(ConnectorError,'did not confirm'):
                self.connector.create_private_meal(self.parent_one,meal,'save-tacos-001')


if __name__=='__main__':
    unittest.main()
