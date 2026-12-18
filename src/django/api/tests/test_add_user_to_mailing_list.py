from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from api.views.user.add_user_to_mailing_list import (
    HUBSPOT_CONTACT_URL,
    HUBSPOT_SUBSCRIBE_URL,
    add_user_to_mailing_list,
)

POST = 'api.views.user.add_user_to_mailing_list.requests.post'
REPORT = (
    'api.views.user.add_user_to_mailing_list.'
    '_report_hubspot_error_to_rollbar'
)


class AddUserToMailingListTest(SimpleTestCase):
    @override_settings(HUBSPOT_API_KEY='key', HUBSPOT_SUBSCRIPTION_ID=None)
    @patch(POST)
    def test_skips_hubspot_without_subscription_id(self, mock_post):
        add_user_to_mailing_list('user@example.com', 'Example', 'Brand')

        mock_post.assert_not_called()

    @override_settings(HUBSPOT_API_KEY=None, HUBSPOT_SUBSCRIPTION_ID='123')
    @patch(POST)
    def test_skips_hubspot_without_api_key(self, mock_post):
        add_user_to_mailing_list('user@example.com', 'Example', 'Brand')

        mock_post.assert_not_called()

    @override_settings(HUBSPOT_API_KEY='key', HUBSPOT_SUBSCRIPTION_ID='123')
    @patch(REPORT)
    @patch(POST)
    def test_creates_contact_and_subscribes_with_both(
        self, mock_post, mock_report
    ):
        mock_post.return_value = MagicMock(status_code=200)

        add_user_to_mailing_list('user@example.com', 'Example', 'Brand')

        self.assertEqual(
            [c.args[0] for c in mock_post.call_args_list],
            [HUBSPOT_CONTACT_URL, HUBSPOT_SUBSCRIBE_URL],
        )
        mock_report.assert_not_called()
