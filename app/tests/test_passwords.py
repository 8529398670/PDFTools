"""Password sign-in, through the real routes: the toggles, the per-account
block, and the answers that must not say which part was wrong. Also the shared
fixture for test_two_factor.py, which holds the two-factor cases."""
from __future__ import annotations

import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

try:
    from starlette.testclient import TestClient
except ( ImportError , RuntimeError ) as missing:  # Starlette raises RuntimeError
    raise unittest.SkipTest( f"needs httpx2 (pip install httpx2): {missing}" )

from app.core import assets , db , encryption , instances , language
from app.core.static_files import StaticServer
from app.main import build_app
from app.models import credentials , login_tokens , users
from app.models import invite_links
from app.models import two_factor
from app.routes import join as join_routes
from app.routes import two_factor as two_factor_routes
from app.models.attempts import AttemptGuard
from app.tests.support import new_holder

BASE_URL = "https://testserver"


def code_for( secret: str , step_offset: int = 0 ) -> str:
    step = int( time.time() ) // encryption.TOTP_PERIOD_SECONDS + step_offset
    return encryption.totp_code( secret , step )


class AuthRoutesTestCase( unittest.TestCase ):
    def setUp( self ) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup( directory.cleanup )
        self.holder , _ = new_holder( self , app_dir=str( Path( directory.name ) / "data" ) )
        self.cfg = self.holder.boot()
        self.cfg.app_dir.mkdir( parents=True , exist_ok=True )
        ( self.cfg.app_dir / "logs" ).mkdir( exist_ok=True )
        self.set_config( rate_limit_max=100000 , rate_limit_signin_max=100000 )
        self.set_config( two_factor_enabled=True )
        # encrypt_at_rest off, so a test can see what a record really holds.
        self.set_config( encrypt_at_rest=False )
        self.cfg = self.holder.get()
        self.holder._boot = self.cfg
        self.manager = instances.Manager.open( self.cfg )
        self.addCleanup( self.manager.close )
        self.store , release = self.manager.acquire( self.manager.create( "Test" ).iid )
        self.addCleanup( release )
        bundle = assets.resolve( self.cfg.static_dir , self.cfg.language_file )
        app = build_app( self.holder , self.manager , language.parse( bundle.language_yaml ) , StaticServer( bundle.static_dir ) )
        # The instance's seat has no password or two-factor of its own, so
        # "Owner" here is an ordinary admin of the instance.
        self.seat = users.get_user( self.store , users.get_owner_id( self.store ) )
        self.owner = users.create_user( self.store , "Owner" , users.ROLE_ADMIN )
        self.alice = users.create_user( self.store , "Alice" , users.ROLE_USER )
        self.app = app
        self.client = self.new_client()
        # Guards are per process, so each test starts with clean counts.
        two_factor_routes.CODES = AttemptGuard()
        join_routes.PINS = AttemptGuard()

    def set_config( self , **changes: object ) -> None:
        self.holder._current = replace( self.holder.get() , **changes )

    def new_client( self ) -> TestClient:
        return TestClient( self.app , base_url=BASE_URL )

    def sign_in_with_link( self , user_id: int , client: TestClient | None = None ) -> TestClient:
        client = client or self.new_client()
        credential = login_tokens.issue_login_token( self.store , user_id , 600 )
        response = client.post( "/api/login" , json={ "credential": credential } )
        self.assertEqual( response.status_code , 200 )
        return client

    def csrf( self , client: TestClient ) -> str:
        return client.get( "/api/me" ).json()[ "csrf_token" ]

    def enrol( self , client: TestClient ) -> tuple[ str , list[ str ] ]:
        token = self.csrf( client )
        secret = client.post( "/api/account/two-factor/start" , json={ "csrf_token": token } ).json()[ "secret" ]
        response = client.post( "/api/account/two-factor/confirm" , json={ "code": code_for( secret ) , "csrf_token": token } )
        self.assertEqual( response.status_code , 200 )
        return secret , response.json()[ "recovery_codes" ]

class InviteClaimTest( AuthRoutesTestCase ):
    def setUp( self ) -> None:
        super().setUp()
        self.credential , _ = invite_links.issue_invite_link_as( self.store , self.owner.id , "Club" , 10 , 1 )
        joined = self.new_client()
        response = joined.post( "/api/join/create" , json={ "credential": self.credential , "display_name": "Bob" } )
        self.assertEqual( response.status_code , 201 )
        self.bob_client = joined
        self.bob_id = joined.get( "/api/me" ).json()[ "id" ]

    def claim( self , pin: str = "" ) -> object:
        return self.new_client().post( "/api/join/claim" , json={ "credential": self.credential , "user_id": self.bob_id , "pin": pin } )

    def test_two_factor_still_applies_to_a_claim( self ) -> None:
        secret , _ = self.enrol( self.bob_client )
        fresh = self.new_client()
        response = fresh.post( "/api/join/claim" , json={ "credential": self.credential , "user_id": self.bob_id , "pin": "" } )
        self.assertTrue( response.json()[ "two_factor" ] )
        self.assertEqual( fresh.get( "/api/me" ).status_code , 401 )
        finished = fresh.post( "/api/login/two-factor" , json={ "challenge": response.json()[ "challenge" ] , "code": code_for( secret , 1 ) } )
        self.assertEqual( finished.status_code , 200 )
        self.assertEqual( fresh.get( "/api/me" ).json()[ "id" ] , self.bob_id )


def login_rules( cfg: object ) -> object:
    from app.routes.auth import sign_in_rules

    return sign_in_rules( cfg )
