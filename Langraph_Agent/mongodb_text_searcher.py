"""
Simplified MongoDB searcher using text matching instead of semantic search
"""

import os
import re
from typing import List, Dict, Any
from pymongo import MongoClient

class MongoDBTextSearcher:
    """MongoDB text search without semantic dependencies"""
    
    def __init__(self):
        self.client = None
        self.db = None
        
        # Get configuration from environment variables
        self.mongodb_uri = os.getenv("MONGODB_URI", "mongodb+srv://yasiru:5SRV9GAYvwUcQZMK@ecommerce.guntsuc.mongodb.net/")
        self.mongodb_database = os.getenv("MONGODB_DATABASE", "catalogue_db")
        self.collection_name = os.getenv("MONGODB_COLLECTION", "catalogue")  # Single collection for all stores
        
        # Map shop field values to display names
        self.shop_mapping = {
            "glomark.lk": "Glowmark",
            "kapruka.com": "Kapruka",
            "lassanaflora.com": "Lassana Flora",
            "onlinekade.lk": "OnlineKade"
        }
        
        self._initialize()
    
    def _initialize(self):
        """Initialize MongoDB connection"""
        try:
            print(f"[MONGODB] Connecting to MongoDB database: {self.mongodb_database}...")
            self.client = MongoClient(self.mongodb_uri, serverSelectionTimeoutMS=5000)
            # Test connection
            self.client.server_info()
            self.db = self.client[self.mongodb_database]
            print(f"[MONGODB] Connected successfully to collection: {self.collection_name}")
        except Exception as e:
            print(f"[MONGODB] Connection failed: {e}")
            self.client = None
            self.db = None
    
    def search(self, query: str, top_k: int = 10) -> List[Dict]:
        """Search products using text matching across all stores in unified collection"""
        if self.db is None:
            print(f"[MONGODB] Database unavailable for query: {query}")
            return []
        
        try:
            results = []
            query_words = query.lower().split()
            
            try:
                collection = self.db[self.collection_name]
                
                # Create regex pattern for each word
                search_conditions = []
                for word in query_words:
                    word_pattern = {"$regex": re.escape(word), "$options": "i"}
                    search_conditions.append({
                        "$or": [
                            {"title": word_pattern},
                            {"name": word_pattern},
                            {"description": word_pattern},
                            {"category": word_pattern}
                        ]
                    })
                
                # Combine conditions with AND
                if search_conditions:
                    if len(search_conditions) == 1:
                        query_filter = search_conditions[0]
                    else:
                        query_filter = {"$and": search_conditions}
                    
                    # Execute search
                    products = list(collection.find(query_filter, {"_id": 0}).limit(top_k * 2))  # Get more to ensure we have enough after filtering
                    
                    for product in products:
                        # Calculate text similarity score
                        similarity_score = self._calculate_similarity(query, product)
                        
                        # Get shop name from product
                        shop = product.get('shop', product.get('website', 'unknown'))
                        website_display = self.shop_mapping.get(shop, shop)
                        
                        # Standardize product format
                        standardized = {
                            "title": product.get('title', product.get('name', 'Unknown')),
                            "price_lkr": self._extract_price(product),
                            "website": website_display,
                            "shop": shop,  # Original shop identifier
                            "source_url": product.get('source_url', product.get('url', '')),
                            "collection": self.collection_name,
                            "similarity_score": similarity_score,
                            "kg_enhanced": False,
                            "original_query": query,
                            "search_type": "text_mongodb",
                            "image_url": product.get('image_url', ''),
                            "currency": product.get('currency', 'LKR')
                        }
                        results.append(standardized)
                        
            except Exception as e:
                print(f"[MONGODB] Error searching {self.collection_name}: {e}")
            
            # Sort by similarity score and limit results
            results.sort(key=lambda x: x['similarity_score'], reverse=True)
            return results[:top_k]
            
        except Exception as e:
            print(f"[MONGODB] Search error for '{query}': {e}")
            return []
    
    def _extract_price(self, product: Dict) -> float:
        """Extract and convert price to float"""
        # Try different price field names
        price = (product.get('price_LKR') or 
                product.get('price_lkr') or 
                product.get('price') or 
                0)
        
        if isinstance(price, (int, float)):
            return float(price)
        
        if isinstance(price, str):
            # Extract numbers from price string
            price_match = re.search(r'[\d,]+\.?\d*', price.replace(',', ''))
            if price_match:
                return float(price_match.group().replace(',', ''))
        
        return 0.0
    
    def _calculate_similarity(self, query: str, product: Dict) -> float:
        """Calculate text similarity score"""
        query_words = set(query.lower().split())
        
        # Combine all text fields
        text_fields = [
            product.get('title', ''),
            product.get('name', ''),
            product.get('description', ''),
            product.get('category', '')
        ]
        product_text = ' '.join(str(field) for field in text_fields if field).lower()
        product_words = set(product_text.split())
        
        if not query_words or not product_words:
            return 0.0
        
        # Calculate Jaccard similarity
        intersection = len(query_words.intersection(product_words))
        union = len(query_words.union(product_words))
        
        return intersection / union if union > 0 else 0.0
    
    def close(self):
        """Close MongoDB connection"""
        if self.client:
            self.client.close()

# Test the searcher
if __name__ == "__main__":
    searcher = MongoDBTextSearcher()
    
    # Test searches
    test_queries = ["rice", "tea", "coffee", "chocolate"]
    
    for query in test_queries:
        print(f"\n🔍 Searching for: {query}")
        results = searcher.search(query, top_k=3)
        print(f"📊 Found {len(results)} results:")
        
        for i, result in enumerate(results, 1):
            print(f"   {i}. {result['title']} - LKR {result['price_lkr']} ({result['website']}) [Score: {result['similarity_score']:.3f}]")
    
    searcher.close()
    print("\n✅ Test completed")
