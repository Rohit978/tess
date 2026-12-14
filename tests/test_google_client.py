import pytest
from unittest.mock import MagicMock, patch
import datetime
from tess_cli.core.google_client import GoogleClient

class TestGoogleClientCalendar:
    
    @pytest.fixture
    def mock_build(self):
        with patch('tess_cli.core.google_client.build') as mock_build_fn:
            mock_service = MagicMock()
            mock_build_fn.return_value = mock_service
            yield mock_build_fn, mock_service

    @pytest.fixture
    def client(self, mock_build):
        # Create GoogleClient instance
        client = GoogleClient(credentials_path="mock_creds.json")
        client.creds = MagicMock()
        client.creds.valid = True
        client.authenticate()
        return client

    def test_list_events_success(self, client, mock_build):
        _, mock_service = mock_build
        
        mock_events = {
            'items': [
                {
                    'id': 'evt_1',
                    'summary': 'Test Event 1',
                    'start': {'dateTime': '2026-06-27T10:00:00Z'}
                },
                {
                    'id': 'evt_2',
                    'summary': 'Test Event 2',
                    'start': {'date': '2026-06-28'}
                }
            ]
        }
        mock_service.events.return_value.list.return_value.execute.return_value = mock_events
        
        result = client.list_events(max_results=2)
        
        assert "Test Event 1" in result
        assert "evt_1" in result
        assert "Test Event 2" in result
        assert "evt_2" in result
        assert "2026-06-27T10:00:00Z" in result

    def test_list_events_empty(self, client, mock_build):
        _, mock_service = mock_build
        mock_service.events.return_value.list.return_value.execute.return_value = {}
        
        result = client.list_events()
        assert "No upcoming events found." in result

    def test_create_event_success_iso(self, client, mock_build):
        _, mock_service = mock_build
        mock_service.events.return_value.insert.return_value.execute.return_value = {
            'id': 'new_evt_123',
            'htmlLink': 'https://calendar.google.com/event?id=new_evt_123'
        }
        
        result = client.create_event(
            summary="Meeting",
            start_time_str="2026-06-27T15:00:00Z",
            duration_minutes=30
        )
        
        assert "Event created" in result
        assert "new_evt_123" in result
        assert "https://calendar.google.com/event" in result
        
        insert_mock = mock_service.events.return_value.insert
        insert_mock.assert_called_once()
        called_args, called_kwargs = insert_mock.call_args
        assert called_kwargs['calendarId'] == 'primary'
        body = called_kwargs['body']
        assert body['summary'] == 'Meeting'
        assert '2026-06-27T15:00:00+00:00' in body['start']['dateTime']
        assert '2026-06-27T15:30:00+00:00' in body['end']['dateTime']

    def test_create_event_fallback_parsing(self, client, mock_build):
        _, mock_service = mock_build
        mock_service.events.return_value.insert.return_value.execute.return_value = {
            'id': 'new_evt_456',
            'htmlLink': 'http://calendar.google.com'
        }
        
        result = client.create_event(
            summary="Lunch",
            start_time_str="2026-06-27 12:30",
            duration_minutes=60
        )
        
        assert "Event created" in result
        
        insert_mock = mock_service.events.return_value.insert
        called_args, called_kwargs = insert_mock.call_args
        body = called_kwargs['body']
        assert '2026-06-27T12:30:00+00:00' in body['start']['dateTime']
        assert '2026-06-27T13:30:00+00:00' in body['end']['dateTime']

    def test_create_event_invalid_date(self, client):
        result = client.create_event(
            summary="Bad Date",
            start_time_str="not-a-date",
            duration_minutes=60
        )
        assert "Error" in result
        assert "parse" in result.lower() or "format" in result.lower() or "string" in result.lower()

    def test_delete_event_success(self, client, mock_build):
        _, mock_service = mock_build
        mock_service.events.return_value.delete.return_value.execute.return_value = {}
        
        result = client.delete_event("evt_to_delete")
        assert "deleted successfully" in result
        
        delete_mock = mock_service.events.return_value.delete
        delete_mock.assert_called_once_with(calendarId='primary', eventId='evt_to_delete')

    def test_delete_event_missing_id(self, client):
        result = client.delete_event("")
        assert "Error: No event_id provided" in result
