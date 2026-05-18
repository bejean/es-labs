#!/usr/bin/env python3
#             token = "***REMOVED***"
import sys
import os

# Add the modules directory to the Python path
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'modules'))

from nlp_keywords.factory import NlpKeywordsFactory

def test_keybert_basic():
    """Test basic KeyBERT functionality"""
    print("=== Testing KeyBERT Basic Functionality ===")
    
    # Sample text for testing
    test_text = """
    Machine learning is a subset of artificial intelligence that enables computers to learn 
    and improve from experience without being explicitly programmed. Deep learning, neural networks, 
    and natural language processing are key areas in machine learning that have revolutionized 
    how we approach data analysis and automation.
    """
    
    # Test with KeyBERT using factory
    try:
        keybert_extractor = NlpKeywordsFactory.build(
            "keybert", 
            model="all-MiniLM-L6-v2", 
            score_threshold=0.3
        )
        
        keywords = keybert_extractor.get_keywords(test_text)
        print(f"KeyBERT extracted {len(keywords)} keywords:")
        for kw in keywords:
            print(f"  - {kw}")
        
        if hasattr(keybert_extractor, 'warning_message') and keybert_extractor.warning_message:
            print(f"Warning: {keybert_extractor.warning_message}")
            
        print("✓ KeyBERT test passed")
        return True
        
    except Exception as e:
        print(f"✗ KeyBERT test failed: {e}")
        return False

def test_keyllm_functionality():
    """Test KeyLLM functionality (if available)"""
    print("\n=== Testing KeyLLM Functionality ===")
    
    test_text = """
    Python is a high-level programming language known for its simplicity and readability. 
    It's widely used in data science, web development, automation, and artificial intelligence. 
    Libraries like NumPy, pandas, and scikit-learn make Python powerful for data analysis.
    """
    
    # Test with KeyLLM using factory (note: this requires API keys for LLM models)
    try:
        keyllm_extractor = NlpKeywordsFactory.build(
            "keyllm",
            llm_model="gpt-3.5-turbo",  # This would require OpenAI API key
            fallback_model="all-MiniLM-L6-v2",
            score_threshold=0.3
        )
        
        keywords = keyllm_extractor.get_keywords(test_text)
        print(f"KeyLLM extracted {len(keywords)} keywords:")
        for kw in keywords:
            print(f"  - {kw}")
            
        if hasattr(keyllm_extractor, 'warning_message') and keyllm_extractor.warning_message:
            print(f"Warning: {keyllm_extractor.warning_message}")
            
        print("✓ KeyLLM test completed (may have fallen back to KeyBERT)")
        return True
        
    except Exception as e:
        print(f"✗ KeyLLM test failed: {e}")
        return False

def test_factory_functionality():
    """Test factory pattern for both implementations"""
    print("\n=== Testing Factory Pattern ===")
    
    try:
        # Test KeyBERT creation
        keybert = NlpKeywordsFactory.build("keybert", model="all-MiniLM-L6-v2", score_threshold=0.5)
        print("✓ KeyBERT factory creation successful")
        
        # Test KeyLLM creation
        keyllm = NlpKeywordsFactory.build("keyllm", llm_model="gpt-3.5-turbo", score_threshold=0.5)
        print("✓ KeyLLM factory creation successful")
        
        # Test invalid type
        try:
            invalid = NlpKeywordsFactory.build("invalid_type")
            print("✗ Factory should have failed for invalid type")
            return False
        except ValueError:
            print("✓ Factory correctly rejected invalid type")
        
        return True
        
    except Exception as e:
        print(f"✗ Factory test failed: {e}")
        return False

if __name__ == "__main__":
    print("Testing KeyBERT and KeyLLM implementations...")
    
    # Test factory functionality
    factory_success = test_factory_functionality()
    
    # Test basic KeyBERT functionality
    keybert_success = test_keybert_basic()
    
    # Test KeyLLM functionality (may fallback to KeyBERT if no API key)
    keyllm_success = test_keyllm_functionality()
    
    print(f"\n=== Test Summary ===")
    print(f"Factory: {'✓ PASSED' if factory_success else '✗ FAILED'}")
    print(f"KeyBERT: {'✓ PASSED' if keybert_success else '✗ FAILED'}")
    print(f"KeyLLM: {'✓ COMPLETED' if keyllm_success else '✗ FAILED'}")
    
    if factory_success and keybert_success:
        print("\n✓ Implementation is working correctly!")
        print("Note: KeyLLM requires API keys for LLM models. Without them, it will fallback to KeyBERT.")
    else:
        print("\n✗ There are issues with the implementation.")
        sys.exit(1)