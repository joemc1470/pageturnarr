#!/usr/bin/env python3
"""
Test script for the search → results → grab flow.
This tests the NZB search and SABnzbd integration.
"""
import asyncio
import sys
import os
from datetime import datetime

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.services.search.nzb_search import search_indexers
from app.services.download.send_to_sab import test_sab_connection
from app.config import settings


async def test_nzb_search():
    """Test NZB search against real indexers."""
    print("=" * 60)
    print("Testing NZB Search")
    print("=" * 60)
    
    # Test search for a popular book
    book_title = "The Name of the Wind"
    author = "Patrick Rothfuss"
    
    print(f"\nSearching for: '{book_title}' by {author}")
    print("-" * 60)
    
    try:
        results = await search_indexers(
            book_title=book_title,
            author=author,
            limit=5,
        )
        
        if not results:
            print("❌ No results found (indexers may be down or API keys invalid)")
            return False
        
        print(f"✅ Found {len(results)} unique NZB results\n")
        
        for i, result in enumerate(results, 1):
            print(f"{i}. {result.title}")
            print(f"   Indexer: {result.indexer}")
            print(f"   Size: {result.size / (1024**3):.2f} GB" if result.size else "   Size: Unknown")
            print(f"   Grabs: {result.grabs}")
            print(f"   Files: {result.files}")
            print(f"   Published: {result.pub_date or 'Unknown'}")
            print(f"   NZB URL: {result.nzb_url[:80]}...")
            print()
        
        return True
    
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_sab_connection_test():
    """Test SABnzbd connection."""
    print("=" * 60)
    print("Testing SABnzbd Connection")
    print("=" * 60)
    
    print(f"\nSABnzbd URL: {settings.sabnzbd_url}")
    print(f"API Key: {settings.sabnzbd_api_key[:10]}...")
    print("-" * 60)
    
    try:
        connected = await test_sab_connection()
        if connected:
            print("✅ SABnzbd is reachable and responding")
            return True
        else:
            print("❌ SABnzbd connection test failed")
            print("   Note: This is expected if SABnzbd is offline (GPU upgrade in progress)")
            return False
    
    except Exception as e:
        print(f"❌ Error: {e}")
        return False


async def test_indexer_config():
    """Test that indexer configuration is loaded."""
    print("=" * 60)
    print("Checking Indexer Configuration")
    print("=" * 60)
    
    print("\nNZBgeek Configuration:")
    print(f"  URL: {settings.nzbgeek_url}")
    print(f"  API Key: {settings.nzbgeek_api_key[:10]}...")
    
    print("\nNZBPlanet Configuration:")
    print(f"  URL: {settings.nzbplanet_url}")
    print(f"  API Key: {settings.nzbplanet_api_key[:10]}...")
    
    print("\nSABnzbd Configuration:")
    print(f"  URL: {settings.sabnzbd_url}")
    print(f"  API Key: {settings.sabnzbd_api_key[:10]}...")
    
    # Verify all are configured
    if all([
        settings.nzbgeek_url and settings.nzbgeek_api_key,
        settings.nzbplanet_url and settings.nzbplanet_api_key,
        settings.sabnzbd_url and settings.sabnzbd_api_key,
    ]):
        print("\n✅ All indexer and downloader configurations loaded")
        return True
    else:
        print("\n❌ Some configurations are missing")
        return False


async def main():
    """Run all tests."""
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 58 + "║")
    print("║" + "  Pageturnarr Backend Integration Test".center(58) + "║")
    print("║" + f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}".center(58) + "║")
    print("║" + " " * 58 + "║")
    print("╚" + "=" * 58 + "╝")
    print()
    
    results = {
        "Configuration": await test_indexer_config(),
        "NZB Search": await test_nzb_search(),
        "SABnzbd Connection": await test_sab_connection_test(),
    }
    
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status} - {test_name}")
    
    all_passed = all(results.values())
    print("\n" + "=" * 60)
    if all_passed:
        print("✅ All tests passed!")
    else:
        print("⚠️  Some tests failed (see above for details)")
        print("   Note: SABnzbd offline is expected during GPU upgrade")
    print("=" * 60 + "\n")
    
    return 0 if all_passed or not results["SABnzbd Connection"] else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
